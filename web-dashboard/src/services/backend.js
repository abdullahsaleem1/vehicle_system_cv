// Adapter between the IVVSP API (FastAPI, docs/api/openapi.json in the main repo) and the dashboard's record shapes
// (the same shapes the demo store uses, see src/data/seed.js). Pages never see API objects: services call these
// mappers on the way in (toDash*) and the request builders on the way out (toApi*).
//
// IDs: the API uses UUIDs. Pages print ids in labels and toasts ("CAM-03", "ALT-1A2B3C", "CASE-2026-0004"), so the
// cameras, alerts, cases and citizen reports get a readable code here and services translate it back with idOf().
// Zones, users, watchlist entries, detections and notifications keep their UUIDs (pages show names or plates).
import { API_URL } from '../config';
import useAuthStore from '../store/authStore';
import { modulesFor } from '../data/constants';

export const API_ORIGIN = new URL(API_URL, window.location.href).origin;   // e.g. http://192.168.1.20:8080
const API_HOST = new URL(API_URL, window.location.href).hostname;

const ts = (v) => (v ? Date.parse(v) : null);
const title = (s) => (s ? String(s).replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase()) : s);
const lower = (s) => (s == null ? s : String(s).trim().toLowerCase().replace(/[\s/]+/g, '_'));
const invert = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [v, k]));

// ---------------------------------------------------------------- plates
// API stores LEA1856; the dashboard shows LEA-1856. Five or six digits are a year and a number: LEA-21-1234.
export const fmtPlate = (p) => {
  if (!p) return '';
  const m = /^([A-Z]+)(?:(\d\d)(?=\d{3,4}$))?(\d+)$/.exec(p);
  return m ? m.slice(1).filter(Boolean).join('-') : p;
};
export const apiPlate = (p) => String(p || '').toUpperCase().replace(/[^A-Z0-9]/g, '');

// ---------------------------------------------------------------- readable codes <-> UUIDs
const toCode = new Map();
const toId = new Map();
const remember = (uuid, code) => { toCode.set(String(uuid), code); toId.set(code, String(uuid)); return code; };
export const codeOf = (uuid) => (uuid == null ? null : toCode.get(String(uuid)) ?? String(uuid));
export const idOf = (code) => (code == null ? null : toId.get(String(code)) ?? String(code));
const UUID_RE = /[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}/gi;
const alertCode = (uuid) => remember(uuid, `ALT-${String(uuid).replace(/-/g, '').slice(0, 6).toUpperCase()}`);

// ---------------------------------------------------------------- media (protected: token in the query string)
export const mediaUrl = (path) => {
  if (!path) return null;
  // the media-only token: an image URL copied from history or a log cannot call the API
  const token = useAuthStore.getState().mediaToken;
  const url = path.startsWith('http') ? path : `${API_ORIGIN}${path}`;
  return token ? `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : url;
};

// ---------------------------------------------------------------- users
// Names of users seen in any payload (case creator, assignee, note authors, uploaders). An officer may not read the
// user list, so names that arrive with the records they belong to are kept here for lookups (hooks/useUserName).
const names = new Map();
const knowName = (id, name) => { if (id && name) names.set(String(id), name); };
export const nameOfId = (id) => names.get(String(id)) || null;

export const toDashUser = (u) => {
  knowName(u.id, u.name);
  return {
    id: String(u.id), name: u.name, email: u.email, phone: u.phone || '', role: u.role, zoneId: u.zone_id ?? null,
    active: u.is_active !== false, createdAt: ts(u.created_at), lastLoginAt: ts(u.last_login_at),
    mfaEnabled: !!u.mfa_enabled, mfaRequired: !!u.mfa_required, lockedUntil: u.locked_until ? ts(u.locked_until) : null,
    zoneIds: u.zone_ids?.map(String) ?? null, gateIds: u.gate_ids?.map(String) ?? null, societyId: u.society_id ?? null,
    can: u.permissions || [], permissions: modulesFor(u.role, u.permissions || []),
  };
};
// where a staff account works: zones, gates or a whole society, depending on the role
const placeOf = (v) => ({
  zone_id: v.zoneIds?.[0] || null, zone_ids: v.zoneIds?.slice(1) || [], gate_ids: v.gateIds || [], society_id: v.societyId || null,
});
export const toApiUserCreate = (v) => ({
  name: v.name, email: v.email, password: v.password, role: v.role, phone: v.phone || null,
  ...placeOf(v),
});
export const toApiUserUpdate = (p) => {
  const out = {};
  if ('name' in p) out.name = p.name;
  if ('role' in p) out.role = p.role;
  if ('zoneIds' in p) Object.assign(out, placeOf(p));
  if ('active' in p) out.is_active = p.active;
  return out;
};

// ---------------------------------------------------------------- zones
const ZONE_COLORS = ['#3880f0', '#22a06b', '#e5a23c', '#b07cff', '#e5484d', '#0ea5a4', '#f97316', '#64748b'];
export const toDashZone = (z, i = 0) => {   // i: position in the list, picks a default map colour
  const t = z.alert_thresholds || {};
  const ring = z.boundary?.coordinates?.[0] || [];
  const pts = ring.map(([lng, lat]) => [lat, lng]);
  if (pts.length > 3 && pts[0][0] === pts[pts.length - 1][0] && pts[0][1] === pts[pts.length - 1][1]) pts.pop();
  return {
    id: String(z.id), name: z.name, area: z.description || z.city || '', city: z.city || '',
    color: t.map_color || ZONE_COLORS[i % ZONE_COLORS.length], boundary: pts,
    societyId: z.society_id ?? null, center: [z.center_lat, z.center_lng], cameraCount: z.camera_count ?? 0, createdAt: ts(z.created_at),
    thresholds: {
      speedLimit: t.speed_limit_kmh ?? 70,
      minConfidence: Math.round((t.min_plate_confidence ?? 0.4) * 100),
      cloneWindowMin: t.clone_window_min ?? 15,
    },
  };
};
export const toApiZone = (d) => {
  const out = {};
  if (d.name !== undefined) out.name = d.name;
  if (d.area !== undefined) out.description = d.area;
  if (d.societyId) out.society_id = d.societyId;
  if (d.boundary) {
    const ring = d.boundary.map(([lat, lng]) => [lng, lat]);
    out.boundary = { type: 'Polygon', coordinates: [[...ring, ring[0]]] };
  }
  if (d.thresholds || d.color) {
    const t = d.thresholds || {};
    out.alert_thresholds = {
      min_plate_confidence: (t.minConfidence ?? 40) / 100, speed_limit_kmh: t.speedLimit ?? 70,
      clone_window_min: t.cloneWindowMin ?? 15, ...(d.color ? { map_color: d.color } : {}),
    };
  }
  return out;
};

// ---------------------------------------------------------------- cameras
const CAM_STATUS = { online: 'online', degraded: 'degraded', offline: 'offline', offline_caching: 'offline' };
// a viewing link from GET /cameras/:id/preview: signed by the API and valid for a minute, so it is fetched when needed
// On a server with HTTPS the web server passes the camera program's port on (deploy/Caddyfile).
export const previewUrl = (link) => (API_ORIGIN.startsWith('https:') ? `${API_ORIGIN}/live/${link.port}${link.path}`
  : `http://${API_HOST}:${link.port}${link.path}`);
// CAM-01, CAM-02, ... in registration order; a camera keeps its code for the whole session
let camSeq = 0;
const cameraCode = (uuid) => (toCode.has(String(uuid)) ? toCode.get(String(uuid))
  : remember(uuid, `CAM-${String(++camSeq).padStart(2, '0')}`));
export const toDashCamera = (c) => {
  const status = c.enabled === false ? 'offline' : CAM_STATUS[c.health_status] || 'offline';
  return {
    id: cameraCode(c.id), uuid: String(c.id),
    name: c.name, zoneId: String(c.zone_id), lat: c.lat, lng: c.lng, ip: c.ip_address || '', streamUrl: c.stream_url,
    status, health: c.health_status, enabled: c.enabled !== false, isEdge: !!c.is_edge, fps: c.fps ? Math.round(c.fps) : 0,
    gateId: c.gate_id ?? null, gateDirection: c.gate_direction ?? null, lastSeen: ts(c.last_seen_at), installedAt: ts(c.created_at),
    edgeCache: c.health_status === 'offline_caching' ? 1 : 0, // the API reports "caching", not a count
    previewPort: status !== 'offline' ? c.preview_port || null : null, lanes: c.lanes || [],
  };
};
export const toDashCameras = (list) => [...list]
  .sort((a, b) => ts(a.created_at) - ts(b.created_at))
  .map(toDashCamera);
export const toApiCamera = (d) => {
  const out = {};
  if (d.name !== undefined) out.name = d.name;
  if (d.zoneId !== undefined) out.zone_id = d.zoneId;
  if (d.ip !== undefined) out.ip_address = d.ip || null;
  if (d.streamUrl !== undefined) out.stream_url = d.streamUrl;
  if (d.lanes !== undefined) out.lanes = d.lanes;
  if (d.lat !== undefined) out.lat = d.lat;
  if (d.lng !== undefined) out.lng = d.lng;
  if (d.gateId !== undefined) { out.gate_id = d.gateId || null; out.gate_direction = d.gateId ? d.gateDirection : null; }
  return out;
};

// ---------------------------------------------------------------- detections
const bodyName = (b) => (b === 'suv' ? 'SUV' : title(b));
const vehicleName = (make, model) => (make ? `${make} ${model || ''}`.trim() : null);
export const toDashDescription = (r) => ({
  understood: { ...r.understood, body_types: r.understood.body_types.map(bodyName), since: ts(r.understood.since), until: ts(r.understood.until) },
  items: r.items.map((x) => ({ ...toDashDetection(x.detection), zoneName: x.detection.zone_name, fullMatch: x.full_match })),
});
export const toDashDetection = (d) => ({
  id: String(d.id), ts: ts(d.detected_at), cameraId: codeOf(d.camera_id), cameraName: d.camera_name || null,
  zoneId: String(d.zone_id), plate: d.plate_display || fmtPlate(d.plate), plateRead: !!d.plate,
  // the camera saw a plate (it sends the plate crop even when it could not read the text); false = no plate in view
  plateSeen: !!d.plate || !!d.plate_crop_url,
  confidence: d.plate_confidence ?? d.vehicle_confidence ?? 0, vehicleConfidence: d.vehicle_confidence ?? null,
  color: title(d.color) || 'Unknown', type: bodyName(d.body_type) || title(d.vehicle_type) || 'Unknown',
  name: vehicleName(d.make, d.model), nameConfidence: d.model_confidence ?? null,
  reid: d.track_id != null ? `${codeOf(d.camera_id)}-T${d.track_id}` : null, reidMatch: null, reidScore: null,
  speed: null, direction: null, lowLight: false,
  synced: true, cached: d.source === 'edge', watchlistHit: !!d.watchlist_hit, clone: false, alertId: null,
  snapshot: d.snapshot_url || null, plateCrop: d.plate_crop_url || null,
  correctedAt: ts(d.corrected_at), plateAsRead: fmtPlate(d.plate_as_read),
});

export const toDashVehicle = (v) => ({
  plate: v.plate_display, registry: v.registry, watchReason: v.watchlist_reason ? WATCH_REASON[v.watchlist_reason] || title(v.watchlist_reason) : null,
  sightings: v.sightings.map((s) => ({ ...toDashDetection(s), zoneName: s.zone_name, lat: s.lat, lng: s.lng })),
});

// ---------------------------------------------------------------- alerts
const ALERT_STATUS = { new: 'New', acknowledged: 'Acknowledged', escalated: 'Escalated', closed: 'Closed' };
const alertType = (a) => {
  if (a.alert_type === 'watchlist_hit') return a.details?.reason === 'stolen' ? 'stolen' : 'watchlist';
  if (a.alert_type === 'suspicious_report') return 'report';
  return a.alert_type; // clone | anomaly
};
export const toDashAlert = (a) => {
  const history = [{ at: ts(a.created_at), by: 'System', action: 'Alert raised' }];
  if (a.admin_action) {
    const m = /^(\w+) by (.+?)(?:: (.*))?$/.exec(a.admin_action);
    history.push({ at: ts(a.updated_at), by: m ? m[2] : 'Administrator', action: m ? `${title(m[1])}${m[3] ? `: ${m[3]}` : ''}` : a.admin_action });
  }
  return {
    id: alertCode(a.id), ts: ts(a.created_at), type: alertType(a), severity: a.severity, status: ALERT_STATUS[a.status] || 'New',
    plate: fmtPlate(a.plate), zoneId: a.zone_id ? String(a.zone_id) : null, cameraId: a.camera_id ? codeOf(a.camera_id) : null,
    cameraName: a.camera_name || null,
    reason: a.details?.sightings > 1 ? `${a.title} (seen ${a.details.sightings} times)` : a.title,
    color: a.vehicle_color ? title(a.vehicle_color) : null, vehicleType: a.vehicle_type ? title(a.vehicle_type) : null, vehicleName: vehicleName(a.vehicle_make, a.vehicle_model), detectionId: a.detection_id ? String(a.detection_id) : null,
    caseId: a.case_id ? codeOf(a.case_id) : null, assignedTo: a.assigned_to ? String(a.assigned_to) : null,
    details: a.details || {}, snapshot: a.snapshot_url || null, history,
    closedReason: a.status === 'closed' ? (a.admin_action || 'Closed') : undefined,
  };
};

// An accident with the vehicles in it, the vehicles near it, and where they were seen next
export const toDashAccident = (a) => ({
  ...toDashAlert(a), occurredAt: ts(a.occurred_at), pictures: a.pictures || [], lat: a.lat, lng: a.lng,
  vehicles: (a.details?.vehicles || []).map((v) => ({
    track: v.track_id, plate: fmtPlate(v.plate), type: title(v.type) || 'Vehicle', color: title(v.color) || null, name: vehicleName(v.make, v.model),
    left: v.left_scene ?? null, leftAfter: v.left_after_s ?? null, detectionId: v.detection_id || null,
  })),
  response: a.details?.response || {},
  leads: (a.leads || []).map((d) => ({ ...toDashDetection(d), similarity: d.similarity })),
  witnesses: (a.witnesses || []).map(toDashDetection),
  seenAfter: (a.seen_after || []).map((d) => ({ ...toDashDetection(d), involved: d.involved, km: d.distance_km })),
});

// ---------------------------------------------------------------- watchlist
const WATCH_REASON = { stolen: 'Stolen', wanted: 'Wanted', suspect: 'Suspect', lost_plate: 'Lost plate' };
const WATCH_STATUS = { active: 'Active', expired: 'Expired', removed: 'Removed', pending_verification: 'Pending' };
export const toDashWatch = (w) => ({
  id: remember(w.id, `WL-${String(w.id).replace(/-/g, '').slice(0, 6).toUpperCase()}`), uuid: String(w.id),
  plate: w.plate_display || fmtPlate(w.plate), reason: WATCH_REASON[w.reason] || title(w.reason),
  notes: w.notes || '', officerId: w.responsible_officer_id ? String(w.responsible_officer_id) : null,
  expiresAt: w.expiry_date ? ts(`${w.expiry_date}T23:59:59`) : null, status: WATCH_STATUS[w.status] || title(w.status),
  createdBy: w.added_by ? String(w.added_by) : 'system', createdAt: ts(w.created_at),
  source: w.source_report_id ? 'report' : 'manual',
});
const isoDate = (ms) => {
  if (!ms) return null;
  const d = new Date(ms);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
};
export const toApiWatch = (d) => {
  const out = {};
  if (d.plate !== undefined) out.plate = apiPlate(d.plate);
  if (d.reason !== undefined) out.reason = invert(WATCH_REASON)[d.reason] || lower(d.reason);
  if (d.notes !== undefined) out.notes = d.notes || null;
  if (d.expiresAt !== undefined) out.expiry_date = isoDate(d.expiresAt);
  if (d.officerId !== undefined) out.responsible_officer_id = d.officerId || null;
  if (d.status !== undefined) out.status = invert(WATCH_STATUS)[d.status] || lower(d.status);
  return out;
};

// ---------------------------------------------------------------- cases
const CASE_STATUS = { open: 'Open', in_progress: 'In Progress', under_review: 'Under Review', closed: 'Closed' };
export const CASE_TYPE = { vehicle_theft: 'Stolen vehicle', plate_clone: 'Clone plate', traffic_offence: 'Traffic violation', other: 'Other' };
const PRIORITY = { critical: 'Critical', high: 'High', medium: 'Medium', low: 'Low' };
const NOTE_ACTION = { note: 'Note added', status: 'Status changed', case_status: 'Status changed', assignment: 'Assigned',
  case_assigned: 'Assigned', evidence: 'Evidence added', link: 'Linked', created: 'Case created' };

export const toDashCase = (c) => {
  const id = remember(c.id, c.case_number);
  knowName(c.created_by, c.created_by_name);
  knowName(c.assigned_to, c.assigned_to_name);
  (c.timeline || []).forEach((n) => knowName(n.author_id, n.author_name));
  (c.evidence || []).forEach((e) => knowName(e.uploaded_by, e.uploaded_by_name));
  const links = c.links || [];
  const linked = (type) => links.filter((l) => l.target_type === type)
    .map((l) => (type === 'alert' ? alertCode(l.target_id) : codeOf(l.target_id)));
  // server-written texts: "Status -> under_review" (only repeats the from/to shown) and "Linked alert <uuid>"
  // "Evidence added: x.jpg" under the action "Evidence added" says it twice
  const readable = (body) => (body && !/^Status -> /.test(body)
    ? body.replace(/^Evidence added: /, '').replace(UUID_RE, (u) => codeOf(u)) : '');
  // the server's "Case opened" status entry is the same moment as the "Case created" entry added below
  const timeline = (c.timeline || []).filter((n) => !(n.kind === 'status' && !n.from_status && n.to_status === 'open')).map((n) => {
    const body = readable(n.body);
    return {
      id: String(n.id), at: ts(n.created_at), by: n.author_id ? String(n.author_id) : 'system', action: NOTE_ACTION[n.kind] || title(n.kind),
      detail: n.from_status && n.to_status
        ? `${CASE_STATUS[n.from_status] || n.from_status} -> ${CASE_STATUS[n.to_status] || n.to_status}${body ? `. ${body}` : ''}` : body,
    };
  });
  const files = (c.evidence || []).map((e) => ({
    id: String(e.id), type: e.mime_type, name: e.original_name, size: e.size_bytes, note: e.description || '',
    addedBy: String(e.uploaded_by), addedAt: ts(e.created_at), refType: 'file', refId: null, sha256: e.sha256,
    url: e.url || null, dataUrl: e.url && e.mime_type?.startsWith('image/') ? mediaUrl(e.url) : null,
  }));
  const refs = links.filter((l) => ['detection', 'report', 'complaint'].includes(l.target_type)).map((l) => ({
    id: `LNK-${String(l.id).slice(0, 6).toUpperCase()}`, refType: l.target_type === 'complaint' ? 'report' : l.target_type,
    refId: codeOf(l.target_id), name: null, note: l.note || '', addedAt: ts(l.created_at),
    addedBy: l.linked_by ? (knowName(l.linked_by, l.linked_by_name), String(l.linked_by)) : null,
  }));
  return {
    id, uuid: String(c.id), title: c.title, type: CASE_TYPE[c.case_type] || 'Other', description: c.description,
    priority: PRIORITY[c.priority] || 'Medium', status: CASE_STATUS[c.status] || 'Open',
    zoneId: c.zone_id ? String(c.zone_id) : null, createdBy: String(c.created_by), createdAt: ts(c.created_at),
    assignedTo: c.assigned_to ? String(c.assigned_to) : null, assignedToName: c.assigned_to_name || null,
    linkedAlertIds: linked('alert'), linkedReportIds: [...linked('report'), ...linked('complaint')], linkedDetectionIds: linked('detection'),
    evidence: [...files, ...refs], notes: (c.timeline || []).filter((n) => n.kind === 'note').map((n) => ({ id: String(n.id), by: String(n.author_id), at: ts(n.created_at), text: n.body })),
    timeline: [{ id: `${id}-created`, at: ts(c.created_at), by: String(c.created_by), action: 'Case created', detail: '' }, ...timeline],
    resolution: c.resolution_notes || '', closedAt: ts(c.closed_at), archivedAt: ts(c.archived_at), summary: c.summary || null,
  };
};
export const toApiCase = (d) => ({
  title: d.title, case_type: invert(CASE_TYPE)[d.type] || 'other', description: d.description || d.title,
  priority: lower(d.priority) || 'medium', zone_id: d.zoneId || null, assigned_to: d.assignedTo || null,
  alert_ids: (d.linkedAlertIds || []).map(idOf), report_ids: (d.linkedReportIds || []).map(idOf),
});
export const caseStatusApi = invert(CASE_STATUS);

// ---------------------------------------------------------------- citizen reports and complaints
const REPORT_STATUS = { pending: 'New', under_review: 'Under Review', resolved: 'Resolved', dismissed: 'Rejected' };
export const reportStatusApi = { ...invert(REPORT_STATUS), 'Linked to Case': 'under_review' };
const where = (r) => r.address || (r.lat != null ? `${r.lat.toFixed(4)}, ${r.lng.toFixed(4)}` : '—');
export const toDashReport = (r) => {
  const kind = r.report_type === 'suspicious_vehicle' ? 'suspicious' : 'lost_stolen';
  return {
    id: remember(r.id, r.reference), uuid: String(r.id), source: 'report', kind,
    // what the citizen claims about the plate; a suspicious-vehicle report claims nothing
    reportType: { lost_plate: 'Lost', stolen_plate: 'Stolen' }[r.report_type] || null,
    dueAt: r.due_at ? ts(r.due_at) : null, reopened: (r.timeline || []).some((x) => x.step === 'reopened'),
    ts: ts(r.created_at), zoneId: r.zone_id ? String(r.zone_id) : null, plate: fmtPlate(r.plate), description: r.description,
    location: where(r), lat: r.lat, lng: r.lng, status: REPORT_STATUS[r.status] || 'New', adminNotes: r.admin_notes || '',
    crossReference: r.cross_reference || null,
    citizen: { name: r.citizen_name || 'Registered citizen', cnic: '', phone: '' },
    evidence: (r.media || []).map((m) => m.original_name), media: r.media || [], caseId: null,
  };
};
export const toDashComplaint = (c) => ({
  id: remember(c.id, c.reference), uuid: String(c.id), source: 'complaint', kind: 'complaint', category: title(c.category),
  dueAt: c.due_at ? ts(c.due_at) : null, reopened: (c.timeline || []).some((x) => x.step === 'reopened'),
  ts: ts(c.created_at), zoneId: c.zone_id ? String(c.zone_id) : null, plate: fmtPlate(c.plate), description: c.description,
  transcript: c.transcript || null, language: c.transcript_language || null, location: where(c), lat: c.lat, lng: c.lng,
  status: REPORT_STATUS[c.status] || 'New', adminNotes: c.admin_notes || '', voice: !!c.has_audio, audioUrl: c.audio_url || null,
  citizen: { name: c.citizen_name || 'Registered citizen', cnic: '', phone: '' },
  evidence: (c.media || []).map((m) => m.original_name), media: c.media || [], caseId: null,
});

// ---------------------------------------------------------------- audit trail
export const toDashAudit = (l, viewer) => ({
  id: `LOG-${String(l.id).padStart(5, '0')}`, seq: l.id, ts: ts(l.created_at), userId: l.actor_id ? String(l.actor_id) : 'system',
  userName: l.actor_name || (l.actor_role === 'system' ? 'System' : l.actor_role || 'System'), role: l.actor_role || 'system',
  // the API already limits a zone admin to their zone's entries
  zoneId: viewer?.role === 'zone_admin' ? viewer.zoneId : null,
  action: String(l.action).toUpperCase().replace(/\./g, '_'),
  resource: l.resource_type ? `${l.resource_type}${l.resource_id ? `:${codeOf(l.resource_id).slice(0, 18)}` : ''}` : '—',
  details: Object.entries(l.details || {}).filter(([, v]) => v != null && v !== '').map(([k, v]) => `${k}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join(', '),
  ip: l.ip_address || '', prevHash: l.prev_hash || null, hash: l.hash || null,
});

// ---------------------------------------------------------------- notifications
const notifLink = (n) => {
  if (n.ref_type === 'alert') return 'alerts';
  if (n.ref_type === 'case' && n.ref_id) return `cases/${codeOf(n.ref_id)}`;
  if (['report', 'complaint'].includes(n.ref_type)) return 'reports';
  if (n.ref_type === 'contact_request') return 'contacts';
  return null;
};
export const toDashNotification = (n, userId) => ({
  id: String(n.id), ts: ts(n.created_at), type: n.kind, title: n.title, body: n.body, link: notifLink(n),
  audience: { userId }, readBy: n.read ? [userId] : [],
});

// ---------------------------------------------------------------- privacy settings / consents
export const toDashSettings = (p) => ({
  retention: {
    detections: p.retention_days?.detections_unlinked ?? 90, caseExtraDays: p.retention_days?.case_linked_after_close ?? 180,
    reports: p.retention_days?.reports ?? 365,
    notifications: p.retention_days?.notifications ?? 90, gateLog: p.retention_days?.gate_log ?? 90,
  },
  anonymization: {
    cnic: p.anonymize?.cnic_in_exports ?? true, phone: p.anonymize?.phone_in_exports ?? true,
    citizenName: p.anonymize?.citizen_name ?? false,
  },
});
export const toApiSettings = (s) => ({
  retention_days: {
    detections_unlinked: s.retention.detections, case_linked_after_close: s.retention.caseExtraDays,
    reports: s.retention.reports, notifications: s.retention.notifications ?? 90,
    gate_log: s.retention.gateLog ?? 90,
  },
  anonymize: {
    cnic_in_exports: s.anonymization.cnic, phone_in_exports: s.anonymization.phone, citizen_name: s.anonymization.citizenName,
    plates_in_public_stats: true,
  },
});
const CONSENT_PURPOSE = { data_processing: 'Data processing (registration)', location: 'Location use', notifications: 'Notifications' };
export const toDashConsent = (c) => ({
  id: String(c.id), citizen: c.citizen_name, cnic: '', purpose: CONSENT_PURPOSE[c.consent_type] || title(c.consent_type),
  grantedAt: ts(c.created_at), status: c.granted ? 'Active' : 'Revoked', policyVersion: c.policy_version,
});

// ---------------------------------------------------------------- tokens
export const sessionFromTokens = (body) => ({
  accessToken: body.access_token ?? null,
  refreshToken: body.refresh_token ?? null,
  mediaToken: body.media_token ?? null,
  expiresIn: body.access_expires_at ? Math.max(60, Math.round((ts(body.access_expires_at) - Date.now()) / 1000)) : undefined,
});
