import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { ROLE_BASE } from '../data/constants';
import useAuthStore from '../store/authStore';
import useDataStore from '../store/dataStore';
import { HEALTH_REFRESH_SEC, USE_MOCK_DATA, ENDPOINTS } from '../config';
import { http } from '../services/api';
import { nameOfId } from '../services/backend';
import { message } from '../utils/toast';
import { inReach } from '../utils/access';

// forces a re-render every `ms` so relative times ("3m ago") and countdowns stay fresh
export const useNow = (ms = 3000) => {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
};

const inZone = (user) => (x) => inReach(user, x.zoneId);

// Role + zone scoping (NFR-07): zone admins only ever receive their own zone's data.
export const useScoped = () => {
  const user = useAuthStore((s) => s.user);
  const zones = useDataStore((s) => s.zones);
  const cameras = useDataStore((s) => s.cameras);
  const detections = useDataStore((s) => s.detections);
  const alerts = useDataStore((s) => s.alerts);
  const cases = useDataStore((s) => s.cases);
  const reports = useDataStore((s) => s.reports);
  const auditLogs = useDataStore((s) => s.auditLogs);
  return useMemo(() => {
    // API mode: the server has already sent only what this user may see
    if (!USE_MOCK_DATA) return { user, zones, cameras, detections, alerts, cases, reports, auditLogs };
    const z = inZone(user);
    const isOfficer = user?.role === 'officer';
    return {
      user,
      zones: user?.role === 'super_admin' ? zones : zones.filter((x) => x.id === user?.zoneId),
      cameras: isOfficer ? [] : cameras.filter(z),
      detections: isOfficer ? [] : detections.filter(z),
      alerts: isOfficer ? [] : alerts.filter(z),
      cases: isOfficer ? cases.filter((c) => c.assignedTo === user.id) : cases.filter(z),
      reports: isOfficer ? [] : reports.filter(z),
      auditLogs: user?.role === 'super_admin' ? auditLogs : auditLogs.filter((l) => l.zoneId === user?.zoneId || l.userId === user?.id),
    };
  }, [user, zones, cameras, detections, alerts, cases, reports, auditLogs]);
};

export const useUserName = () => {
  const users = useDataStore((s) => s.users);
  const me = useAuthStore((s) => s.user);
  return (id) => users.find((u) => u.id === id)?.name || (me && id === me.id ? me.name : null) || nameOfId(id)
    || (id === 'system' ? 'System' : id ? 'Unknown user' : 'Unassigned');
};

export const useNotifications = () => {
  const user = useAuthStore((s) => s.user);
  const all = useDataStore((s) => s.notifications);
  return useMemo(() => all.filter((n) => {
    const a = n.audience || {};
    if (a.userId) return a.userId === user?.id;
    if (a.roles && !a.roles.includes(user?.role)) return false;
    if (a.zoneId && user?.role !== 'super_admin') return inReach(user, a.zoneId);
    return true;
  }), [all, user]);
};

// NFR-21: infrastructure health, refreshed every 30 s. API mode: GET /system/health; demo: simulated metrics.
export const useSystemHealth = () => {
  const cameras = useDataStore((s) => s.cameras);
  const make = () => ({ cpu: Math.round(28 + Math.random() * 30), mem: Math.round(48 + Math.random() * 22), api: Math.round(120 + Math.random() * 160), at: Date.now() });
  const [m, setM] = useState(() => (USE_MOCK_DATA ? make() : { cpu: null, mem: null, api: null, at: null }));
  useEffect(() => {
    let alive = true;
    const load = () => {
      if (USE_MOCK_DATA) { setM(make()); return; }
      http.get(ENDPOINTS.health).then((h) => alive && setM({
        cpu: h.cpu_percent != null ? Math.round(h.cpu_percent) : null, mem: h.memory_percent != null ? Math.round(h.memory_percent) : null,
        api: h.api_latency_ms_p95 != null ? Math.round(h.api_latency_ms_p95) : null, gpu: h.gpu || null, db: h.database,
        ws: h.websocket_clients, rpm: h.requests_last_minute, uptime: h.uptime_s, at: Date.now(),
      })).catch(() => null);
    };
    if (!USE_MOCK_DATA) load();
    const t = setInterval(load, HEALTH_REFRESH_SEC * 1000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  const online = cameras.filter((c) => c.status === 'online').length;
  const degraded = cameras.filter((c) => c.status === 'degraded').length;
  return { ...m, cams: { online, degraded, offline: cameras.length - online - degraded, total: cameras.length } };
};

// Detections since local midnight. Demo: counted from the store. API mode: the browser holds only the latest few
// hundred detections, so the server's count (refreshed every minute) plus the live ones that arrived since.
export const useDetectionsToday = (detections) => {
  const now = useNow(5000);
  const startOfDay = new Date(now).setHours(0, 0, 0, 0);
  const [server, setServer] = useState(null); // { count, at, day }
  useEffect(() => {
    if (USE_MOCK_DATA) return undefined;
    let alive = true;
    const load = () => {
      const day = new Date().setHours(0, 0, 0, 0);
      http.get(ENDPOINTS.stats, { day_start: new Date(day).toISOString() })
        .then((r) => alive && setServer({ count: r.detections_today, at: Date.now(), day })).catch(() => null);
    };
    load();
    const t = setInterval(load, 60000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  if (USE_MOCK_DATA || !server || server.day !== startOfDay) return detections.filter((d) => d.ts >= startOfDay).length;
  return server.count + detections.filter((d) => d.ts > server.at).length;
};

// live detection rate over the last minute
export const useRate = (detections) => {
  const now = useNow(2000);
  return detections.filter((d) => now - d.ts < 60000).length;
};

export const distribution = (items, key) => {
  const map = {};
  items.forEach((i) => { map[i[key]] = (map[i[key]] || 0) + 1; });
  return Object.entries(map).map(([name, value]) => ({ name, value })).sort((a, b) => b.value - a.value);
};

export const useLookups = () => {
  const zones = useDataStore((s) => s.zones);
  const cameras = useDataStore((s) => s.cameras);
  return {
    zoneName: (id) => zones.find((z) => z.id === id)?.name || id || '-',
    zoneColor: (id) => zones.find((z) => z.id === id)?.color || '#3880f0',
    camName: (id) => cameras.find((c) => c.id === id)?.name || id || '-',
  };
};

// animated counter: counts up to the target whenever it changes
// Animates a number to its new value. It starts from the value on screen, not from 0, so a figure that changes every
// second (live detections) moves smoothly instead of restarting its animation from 0 on every update.
export const useCountUp = (target, duration = 900) => {
  const [value, setValue] = useState(0);
  const shown = useRef(0);
  useEffect(() => {
    let frame;
    let start = null;
    const from = shown.current;
    const step = (ts) => {
      if (start == null) start = ts;
      const p = Math.min((ts - start) / duration, 1);
      shown.current = Math.round(from + (target - from) * p);
      setValue(shown.current);
      if (p < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [target, duration]);
  return value;
};

// navigate to a module of the signed-in role with an absolute path, e.g. go('alerts') -> /zone-admin/alerts
// (relative paths break inside the nested role routes, they resolve to /zone-admin/dashboard/alerts)
export const useRoleNav = () => {
  const navigate = useNavigate();
  const role = useAuthStore((s) => s.user?.role);
  return (path) => navigate(`${ROLE_BASE[role] || ''}/${String(path).replace(/^\//, '')}`);
};

// Run a service call with consistent feedback: busy flag while pending, success toast, readable error toast.
// `quiet` skips the error toast when the caller shows the error itself (e.g. on a form field).
// const [run, busy] = useAction();  run(() => caseService.close(id, text), { success: 'Case closed', key: 'close' })
export const useAction = () => {
  const [busy, setBusy] = useState(null);
  const run = useCallback(async (fn, { success, error, key = true, quiet = false } = {}) => {
    setBusy(key);
    try {
      const data = await fn();
      if (success) message.success(typeof success === 'function' ? success(data) : success);
      return { ok: true, data };
    } catch (e) {
      if (!quiet) message.error(error || e?.message || 'Something went wrong. Please try again.');
      return { ok: false, error: e };
    } finally {
      setBusy(null);
    }
  }, []);
  return [run, busy];
};
