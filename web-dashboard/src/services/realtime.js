// Real-time layer. Two interchangeable modes (see config.js):
//  * mock  : an in-browser engine that behaves like connected cameras + ANPR/attribute/Re-ID engines
//  * api   : the IVVSP API WebSocket (/ws). Events are mapped to the dashboard's shapes by services/backend.js (FR-02)
import { create } from 'zustand';
import { USE_MOCK_REALTIME, RECONNECT_SEC } from '../config';
import useDataStore from '../store/dataStore';
import useAuthStore from '../store/authStore';
import { generateDetection } from '../data/detectionGen';
import { rand, pick } from '../utils/format';
import { refreshSession } from './api';
import * as B from './backend';
import { reloadCollection } from './dataService';
import { message } from '../utils/toast';

export const useRealtime = create(() => ({
  connected: USE_MOCK_REALTIME,
  reconnectIn: 0,
  received: 0,
  discarded: 0,
  lastEventAt: null,
  lastPassage: null, // newest gate entry or exit; the gate log reloads when it changes
  mode: USE_MOCK_REALTIME ? 'Simulated cameras' : 'Live cameras',
}));
const rt = useRealtime;

let refs = 0;
let timers = [];
let nextAt = {};
let socket = null;
let reconnectTimer = null;

// ---------------------------------------------------------------- mock camera engine
const tickCameras = () => {
  if (!rt.getState().connected) return;
  const s = useDataStore.getState();
  const now = Date.now();
  s.cameras.forEach((cam) => {
    if (nextAt[cam.id] == null) nextAt[cam.id] = now + rand(300, 7000);
    if (now < nextAt[cam.id]) return;
    nextAt[cam.id] = now + rand(6000, 16000) * (cam.status === 'degraded' ? 1.8 : 1);
    const zone = s.zones.find((z) => z.id === cam.zoneId);
    if (!zone) return;
    const watchPlates = s.watchlist.filter((w) => w.status === 'Active').map((w) => w.plate);
    const det = generateDetection(cam, zone, { watchPlates, recent: s.detections.slice(0, 80), ts: now });
    if (cam.status === 'offline') { // edge AI keeps working offline and caches locally (FR-19 / NFR-11)
      s.bufferEdgeDetection(cam.id, { ...det, synced: false, cached: true });
      return;
    }
    if (det.confidence * 100 < zone.thresholds.minConfidence) { // below the zone's confidence threshold: discarded
      rt.setState((r) => ({ discarded: r.discarded + 1 }));
      return;
    }
    s.ingestDetection(det);
    rt.setState((r) => ({ received: r.received + 1, lastEventAt: now }));
  });
};

const REPORT_SAMPLES = [
  { kind: 'suspicious', plate: 'LHR-9087', description: 'Blue truck idling outside the bank for over an hour.', location: 'Main Boulevard', evidence: ['truck.jpg'] },
  { kind: 'complaint', category: 'Signal violation', plate: 'LEA-2201', description: 'Sedan jumped the red light at the roundabout.', location: 'Liberty Roundabout', evidence: [], voice: true },
  { kind: 'lost_stolen', reportType: 'Lost', plate: 'ISB-1180', description: 'Lost my rear number plate on the highway.', location: 'Islamabad Expressway', evidence: [] },
  { kind: 'complaint', category: 'Illegal parking', plate: '', description: 'Cars parked on the footpath near the hospital.', location: 'Hospital Road', evidence: ['parking.jpg'] },
];
const CITIZENS = [
  { name: 'Nida Hassan', cnic: '35202-4455123-4', phone: '0300-4455123' }, { name: 'Imran Qureshi', cnic: '61101-2299887-7', phone: '0312-2299887' },
  { name: 'Sadia Rauf', cnic: '37405-8877665-2', phone: '0333-8877665' }, { name: 'Tahir Mehmood', cnic: '33100-6655443-1', phone: '0345-6655443' },
];

const tickHousekeeping = () => {
  const s = useDataStore.getState();
  s.autoEscalate();
  s.expireWatchlist();
  // camera health: occasional degradation / recovery (heartbeat)
  s.cameras.forEach((cam) => {
    if (cam.status === 'online' && Math.random() < 0.012) s.setCameraStatus(cam.id, 'degraded', false);
    else if (cam.status === 'degraded' && Math.random() < 0.2) s.setCameraStatus(cam.id, 'online', false);
  });
  // a new citizen report from the mobile app now and then
  if (rt.getState().connected && s.reports.length < 40 && Math.random() < 0.1) {
    const zone = pick(s.zones);
    s.addReport({ ...pick(REPORT_SAMPLES), zoneId: zone.id, citizen: pick(CITIZENS) });
  }
};

const startMock = () => {
  timers.push(setInterval(tickCameras, 1000));
  timers.push(setInterval(tickHousekeeping, 10000));
  tickHousekeeping();
};

// ---------------------------------------------------------------- normalisers (demo engine and imported records)
// Fill gaps only (missing history, string timestamps, 0-100 confidence) so one malformed record cannot crash a page.
const toTs = (v) => (typeof v === 'number' ? v : Date.parse(v) || Date.now());
export const normalizeDetection = (d) => ({
  ...d,
  id: String(d.id),
  ts: toTs(d.ts),
  plate: d.plate || '',
  plateRead: d.plateRead ?? !!d.plate,
  confidence: d.confidence > 1 ? d.confidence / 100 : (d.confidence ?? 0),
  color: d.color || 'Unknown',
  type: d.type || 'Unknown',
  reid: d.reid || null,
  reidMatch: d.reidMatch ?? null,
  reidScore: d.reidScore ?? null,
  speed: d.speed ?? 0,
  synced: d.synced ?? true,
  watchlistHit: !!d.watchlistHit,
  clone: !!d.clone,
  alertId: d.alertId ?? null,
});
export const normalizeAlert = (a) => ({
  ...a,
  id: String(a.id),
  ts: toTs(a.ts),
  plate: a.plate || '',
  status: a.status || 'New',
  severity: a.severity || 'low',
  reason: a.reason || '',
  caseId: a.caseId ?? null,
  history: Array.isArray(a.history) ? a.history.map((h) => ({ ...h, at: toTs(h.at) })) : [{ at: toTs(a.ts), by: 'System', action: 'Alert raised' }],
});

// ---------------------------------------------------------------- IVVSP API WebSocket
// ws://<api-host>/ws?token=<access token>. Envelope: {event, zone_id, data, ts}. The server already scopes events to
// the user's zone. Close code 4401 = token rejected: refresh once, then reconnect. A text "ping" every 30 s keeps
// proxies from closing an idle socket.
let pingTimer = null;
let backoff = 1;
const wsUrl = () => `${B.API_ORIGIN.replace(/^http/, 'ws')}/ws?token=${encodeURIComponent(useAuthStore.getState().accessToken || '')}`;

const onEvent = ({ event, data }) => {
  const store = useDataStore.getState();
  switch (event) {
    case 'detection.created':
      store.addDetection(B.toDashDetection(data));
      rt.setState((r) => ({ received: r.received + 1, lastEventAt: Date.now() }));
      break;
    case 'detection.updated': // staff corrected its plate
      if (store.detections.some((d) => d.id === String(data.id))) store.upsertItem('detections', B.toDashDetection(data));
      break;
    case 'alert.created':
    case 'alert.updated':
      // the API sends its own notification.created events, so no extra in-app notification here
      store.upsertItem('alerts', B.toDashAlert(data));
      break;
    case 'camera.health': {
      const code = B.codeOf(data.camera_id);
      const status = { online: 'online', degraded: 'degraded', offline: 'offline', offline_caching: 'offline' }[data.status] || 'offline';
      // only the heartbeat carries fps and the preview port; the detection and edge-sync endpoints send just the
      // status, so a missing field must keep the camera's current value rather than reset it
      const patch = { status, health: data.status, lastSeen: Date.now(), edgeCache: data.status === 'offline_caching' ? 1 : 0 };
      if (data.fps != null) patch.fps = Math.round(data.fps);
      if (status === 'offline') patch.previewPort = null;
      else if (data.preview_port != null) patch.previewPort = data.preview_port;
      store.receiveCameraStatus(code, patch);
      break;
    }
    case 'gate.passage':
      rt.setState({ lastPassage: data });
      break;
    case 'edge.synced':
      message.info(`${data.camera_name || 'Edge camera'} is back online: ${data.inserted} cached detection${data.inserted === 1 ? '' : 's'} synced.`);
      break;
    case 'notification.created':
      store.upsertItem('notifications', B.toDashNotification({ ...data, read: false, created_at: new Date().toISOString() }, useAuthStore.getState().user?.id));
      // a new, late or reopened report changes the queue as well
      if (['report', 'complaint'].includes(data.ref_type)) reloadCollection('reports').catch(() => null);
      break;
    case 'zone.created':
      reloadCollection('zones').catch(() => null);
      break;
    default:
      break; // hello, pong
  }
};

const scheduleReconnect = () => {
  if (refs === 0) return;
  const wait = Math.min(backoff, 10);
  backoff = Math.min(backoff * 2, 10);
  rt.setState({ connected: false, reconnectIn: wait });
  clearInterval(reconnectTimer);
  reconnectTimer = setInterval(() => {
    const left = rt.getState().reconnectIn - 1;
    if (left > 0) { rt.setState({ reconnectIn: left }); return; }
    clearInterval(reconnectTimer);
    startSocket();
  }, 1000);
};

const startSocket = () => {
  if (refs === 0 || socket) return;
  const ws = new WebSocket(wsUrl());
  socket = ws;
  ws.onopen = () => {
    backoff = 1;
    rt.setState({ connected: true, reconnectIn: 0 });
    clearInterval(pingTimer);
    pingTimer = setInterval(() => ws.readyState === WebSocket.OPEN && ws.send('ping'), 30000);
  };
  ws.onmessage = (ev) => {
    try { onEvent(JSON.parse(ev.data)); } catch (e) { console.warn('[realtime] bad event', e, ev.data); }
  };
  ws.onclose = async (ev) => {
    clearInterval(pingTimer);
    if (socket === ws) socket = null;
    if (refs === 0) return;
    if (ev.code === 4401) {
      try { await refreshSession(); } catch { return; } // the HTTP layer signs the user out
    }
    scheduleReconnect();
  };
};

export const startRealtime = () => {
  refs += 1;
  if (refs > 1) return;
  if (USE_MOCK_REALTIME) startMock(); else startSocket();
};

export const stopRealtime = () => {
  refs = Math.max(0, refs - 1);
  if (refs > 0) return;
  timers.forEach(clearInterval);
  timers = [];
  nextAt = {};
  clearInterval(reconnectTimer);
  clearInterval(pingTimer);
  if (socket) { const ws = socket; socket = null; ws.close(1000); }
  backoff = 1;
};

// Full stop on sign-out, whatever the reference count.
export const resetRealtime = () => {
  refs = 1;
  stopRealtime();
  rt.setState({ connected: USE_MOCK_REALTIME, reconnectIn: 0, received: 0, discarded: 0, lastEventAt: null, lastPassage: null });
};

// ---------------------------------------------------------------- UI controls

// Demo helper: drop the connection, then auto-reconnect every RECONNECT_SEC seconds (UC-02 exception flow)
export const simulateDrop = () => {
  if (!USE_MOCK_REALTIME || !rt.getState().connected) return;
  rt.setState({ connected: false, reconnectIn: RECONNECT_SEC * 2 });
  clearInterval(reconnectTimer);
  reconnectTimer = setInterval(() => {
    const left = rt.getState().reconnectIn - 1;
    if (left <= 0) { clearInterval(reconnectTimer); rt.setState({ connected: true, reconnectIn: 0 }); }
    else rt.setState({ reconnectIn: left });
  }, 1000);
};
