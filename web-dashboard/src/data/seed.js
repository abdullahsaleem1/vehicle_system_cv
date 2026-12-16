import { DEFAULT_PERMISSIONS } from './constants';
import { generateDetection, VEHICLES } from './detectionGen';
import { hashPassword } from '../utils/sha256';
import { chainHash } from '../utils/chain';

const MIN = 60000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;
const sq = (lat, lng, d) => [[lat - d, lng - d], [lat - d, lng + d], [lat + d, lng + d], [lat + d, lng - d]];

// tiny deterministic generator so the demo history is the same every time
let seedState = 42;
const rnd = () => { seedState = (seedState * 1664525 + 1013904223) % 4294967296; return seedState / 4294967296; };
const pickS = (a) => a[Math.floor(rnd() * a.length)];

export const buildSeed = () => {
  seedState = 42; // same demo history on every reset
  const now = Date.now();
  const th = (speedLimit) => ({ speedLimit, minConfidence: 70, cloneWindowMin: 15 });

  const zones = [
    { id: 'zone-a', name: 'Zone A', area: 'Lahore - Gulberg', color: '#3880f0', boundary: sq(31.5204, 74.3587, 0.03), thresholds: th(80) },
    { id: 'zone-b', name: 'Zone B', area: 'Islamabad - F-8 Sector', color: '#22a06b', boundary: sq(33.6844, 73.0479, 0.03), thresholds: th(70) },
    { id: 'zone-c', name: 'Zone C', area: 'Rawalpindi - Saddar', color: '#e5a23c', boundary: sq(33.5973, 73.0551, 0.03), thresholds: th(60) },
    { id: 'zone-d', name: 'Zone D', area: 'Faisalabad - D Ground', color: '#b07cff', boundary: sq(31.4504, 73.135, 0.03), thresholds: th(70) },
  ];

  const camDefs = [
    ['CAM-01', 'Gulberg Main Boulevard', 'zone-a', 31.5204, 74.3587], ['CAM-02', 'MM Alam Road Signal', 'zone-a', 31.5130, 74.3500],
    ['CAM-03', 'Liberty Roundabout', 'zone-a', 31.5290, 74.3680], ['CAM-04', 'F-8 Markaz Entry', 'zone-b', 33.6844, 73.0479],
    ['CAM-05', 'Jinnah Avenue Junction', 'zone-b', 33.6900, 73.0580], ['CAM-06', 'Margalla Road Checkpost', 'zone-b', 33.6770, 73.0390],
    ['CAM-07', 'Saddar Bazaar Crossing', 'zone-c', 33.5973, 73.0551], ['CAM-08', 'Murree Road Flyover', 'zone-c', 33.6040, 73.0650],
    ['CAM-09', 'Raja Bazaar Gate', 'zone-c', 33.5900, 73.0470], ['CAM-10', 'D Ground Chowk', 'zone-d', 31.4504, 73.135],
    ['CAM-11', 'Clock Tower Approach', 'zone-d', 31.4580, 73.1420], ['CAM-12', 'Jail Road Underpass', 'zone-d', 31.4430, 73.1280],
  ];
  const cameras = camDefs.map(([id, name, zoneId, lat, lng], i) => ({
    id, name, zoneId, lat, lng,
    ip: `192.168.${10 + Math.floor(i / 3)}.${11 + i}`,
    streamUrl: `rtsp://192.168.${10 + Math.floor(i / 3)}.${11 + i}:554/stream1`,
    status: id === 'CAM-09' ? 'offline' : id === 'CAM-05' ? 'degraded' : 'online',
    fps: id === 'CAM-05' ? 12 : id === 'CAM-09' ? 0 : 25,
    lastSeen: id === 'CAM-09' ? now - 14 * MIN : now,
    edgeCache: id === 'CAM-09' ? 9 : 0,
    installedAt: now - (40 + i * 3) * DAY,
  }));

  const mkUser = (id, name, email, phone, role, zoneId) => ({
    id, name, email, phone, role, zoneId, active: true, createdAt: now - 60 * DAY, passHash: hashPassword(email, '123456'),
  });
  const users = [
    mkUser('u-super', 'Super Admin', 'super@test.com', '0300-1112233', 'super_admin', null),
    mkUser('u-zone-a', 'Zone Admin', 'zone@test.com', '0301-2223344', 'zone_admin', 'zone-a'),
    mkUser('u-zone-b', 'Hamza Ali', 'zone2@test.com', '0302-3334455', 'zone_admin', 'zone-b'),
    mkUser('u-off-1', 'Officer User', 'officer@test.com', '0333-4445566', 'officer', 'zone-a'),
    mkUser('u-off-2', 'Sana Malik', 'officer2@test.com', '0334-5556677', 'officer', 'zone-a'),
    mkUser('u-off-3', 'Bilal Ahmed', 'officer3@test.com', '0335-6667788', 'officer', 'zone-b'),
  ];

  const watchlist = [
    { id: 'WL-001', plate: 'ISB-5678', reason: 'Wanted', notes: 'Linked to armed robbery, Sector G-9.', officerId: 'u-off-3', expiresAt: now + 60 * DAY, status: 'Active', createdBy: 'u-zone-b', createdAt: now - 12 * DAY, source: 'manual' },
    { id: 'WL-002', plate: 'RWP-9012', reason: 'Stolen', notes: 'Stolen from Saddar parking, FIR 1182.', officerId: 'u-off-1', expiresAt: null, status: 'Active', createdBy: 'u-zone-a', createdAt: now - 9 * DAY, source: 'manual' },
    { id: 'WL-003', plate: 'GUJ-3344', reason: 'Suspect', notes: 'Seen near several reported incidents.', officerId: 'u-off-2', expiresAt: now + 20 * DAY, status: 'Active', createdBy: 'u-zone-a', createdAt: now - 6 * DAY, source: 'manual' },
    { id: 'WL-004', plate: 'LHR-4012', reason: 'Stolen', notes: 'Reported stolen by owner via mobile app.', officerId: null, expiresAt: null, status: 'Active', createdBy: 'system', createdAt: now - 3 * DAY, source: 'report' },
    { id: 'WL-005', plate: 'KHI-6043', reason: 'Suspect', notes: 'Cross-border movement flagged.', officerId: 'u-off-1', expiresAt: now - 2 * DAY, status: 'Expired', createdBy: 'u-super', createdAt: now - 40 * DAY, source: 'manual' },
  ];

  // ---- alerts: 3 live ones matching the original demo + a week of history for the charts ----
  const live = (n, ts, type, severity, status, plate, zoneId, cameraId, reason, extra = {}) => ({
    id: `ALT-${String(n).padStart(4, '0')}`, ts, type, severity, status, plate, zoneId, cameraId, reason, detectionId: null,
    color: VEHICLES.find((v) => v.plate === plate)?.color, vehicleType: VEHICLES.find((v) => v.plate === plate)?.type,
    caseId: null, history: [{ at: ts, by: 'System', action: 'Alert raised' }], ...extra,
  });
  let n = 1;
  const alerts = [];
  const types = [['watchlist', 'high', 'Watchlist hit'], ['speed', 'medium', 'Speed anomaly'], ['anomaly', 'low', 'Unregistered plate'], ['anomaly', 'low', 'Expired tax token'], ['clone', 'high', 'Clone plate suspected']];
  for (let d = 6; d >= 1; d--) {
    const count = 6 + Math.floor(rnd() * 9);
    for (let k = 0; k < count; k++) {
      const [type, severity, reason] = pickS(types);
      const cam = pickS(cameras);
      const v = pickS(VEHICLES);
      const ts = now - d * DAY + Math.floor(rnd() * 20) * HOUR - 2 * HOUR;
      alerts.push(live(n++, ts, type, severity, 'Closed', v.plate, cam.zoneId, cam.id, reason, { closedReason: 'Resolved', history: [{ at: ts, by: 'System', action: 'Alert raised' }, { at: ts + 20 * MIN, by: 'Zone Admin', action: 'Closed' }] }));
    }
  }
  alerts.push(
    live(n++, now - 82 * MIN, 'anomaly', 'low', 'Acknowledged', 'GUJ-3344', 'zone-a', 'CAM-02', 'Unregistered plate', { ackBy: 'u-zone-a', ackAt: now - 70 * MIN }),
    live(n++, now - 38 * MIN, 'stolen', 'high', 'Escalated', 'RWP-9012', 'zone-c', 'CAM-07', 'Reported stolen', { escalatedAt: now - 8 * MIN, caseId: 'CASE-002' }),
    live(n++, now - 4 * MIN, 'watchlist', 'high', 'New', 'ISB-5678', 'zone-b', 'CAM-04', 'Watchlist hit'),
    live(n++, now - 11 * MIN, 'speed', 'medium', 'New', 'LHR-9087', 'zone-a', 'CAM-01', 'Speed anomaly: 118 km/h in 80 zone'),
  );
  alerts.sort((a, b) => b.ts - a.ts);

  // ---- detections for the last ~25 minutes so dashboards are populated immediately ----
  const detections = [];
  for (let i = 0; i < 40; i++) {
    const cam = cameras.filter((c) => c.status !== 'offline')[i % 11];
    const zone = zones.find((z) => z.id === cam.zoneId);
    const d = generateDetection(cam, zone, { watchPlates: [], recent: detections, ts: now - i * 38000 });
    d.clone = false; d.anomaly = null;
    if (d.confidence >= 0.7) detections.push(d);
  }

  const ev = (n, type, name, by, at, note, refType = 'file', refId = null) => ({ id: `EV-${String(n).padStart(3, '0')}`, type, name, size: 184000 + n * 9100, note, addedBy: by, addedAt: at, refType, refId });
  const tl = (at, by, action, detail = '') => ({ id: `${at}-${action}`, at, by, action, detail });
  const cases = [
    { id: 'CASE-001', title: 'Armed robbery suspect vehicle', type: 'Suspicious activity', description: 'Black sedan matched to witness description near G-9. Track movements across Islamabad cameras.', priority: 'Critical', status: 'In Progress', zoneId: 'zone-b', createdBy: 'u-zone-b', createdAt: now - 3 * DAY, assignedTo: 'u-off-3', linkedAlertIds: [], linkedReportIds: ['RPT-002'], linkedDetectionIds: [], evidence: [ev(1, 'image/jpeg', 'witness-photo-g9.jpg', 'u-off-3', now - 2 * DAY, 'Photo supplied by shop owner')], notes: [{ id: 'n1', by: 'u-off-3', at: now - 2 * DAY, text: 'Visited the scene; CCTV footage requested from the plaza.' }], timeline: [tl(now - 3 * DAY, 'Hamza Ali', 'Case created'), tl(now - 3 * DAY + HOUR, 'Hamza Ali', 'Assigned', 'Assigned to Bilal Ahmed'), tl(now - 2 * DAY, 'Bilal Ahmed', 'Status changed', 'Open -> In Progress')], resolution: '' },
    { id: 'CASE-002', title: 'Stolen red sedan, Saddar', type: 'Stolen vehicle', description: 'Vehicle RWP-9012 reported stolen. Alert linked from camera CAM-07.', priority: 'High', status: 'Open', zoneId: 'zone-c', createdBy: 'u-super', createdAt: now - 36 * MIN, assignedTo: 'u-off-1', linkedAlertIds: ['ALT-%'], linkedReportIds: [], linkedDetectionIds: [], evidence: [], notes: [], timeline: [tl(now - 36 * MIN, 'Super Admin', 'Case created'), tl(now - 35 * MIN, 'Super Admin', 'Assigned', 'Assigned to Officer User')], resolution: '' },
    { id: 'CASE-003', title: 'Cloned plate on LEA-2201', type: 'Clone plate', description: 'Same plate seen in two zones within 6 minutes with different body types.', priority: 'High', status: 'Under Review', zoneId: 'zone-a', createdBy: 'u-zone-a', createdAt: now - 5 * DAY, assignedTo: 'u-off-1', linkedAlertIds: [], linkedReportIds: [], linkedDetectionIds: [], evidence: [ev(2, 'application/pdf', 'excise-registry-check.pdf', 'u-off-1', now - 2 * DAY, 'Registry shows silver sedan only'), ev(3, 'video/mp4', 'cam02-clip.mp4', 'u-off-1', now - 2 * DAY, 'Second vehicle is a white van')], notes: [{ id: 'n2', by: 'u-off-1', at: now - 20 * HOUR, text: 'Owner contacted; original vehicle has not left Lahore.' }], timeline: [tl(now - 5 * DAY, 'Zone Admin', 'Case created'), tl(now - 5 * DAY + HOUR, 'Zone Admin', 'Assigned', 'Assigned to Officer User'), tl(now - 4 * DAY, 'Officer User', 'Status changed', 'Open -> In Progress'), tl(now - 20 * HOUR, 'Officer User', 'Submitted for review')], resolution: '' },
    { id: 'CASE-004', title: 'Illegal parking complaints, Liberty', type: 'Traffic violation', description: 'Repeat complaints about commercial vans blocking the Liberty roundabout.', priority: 'Low', status: 'Closed', zoneId: 'zone-a', createdBy: 'u-zone-a', createdAt: now - 14 * DAY, assignedTo: 'u-off-2', linkedAlertIds: [], linkedReportIds: [], linkedDetectionIds: [], evidence: [ev(4, 'image/jpeg', 'liberty-parking.jpg', 'u-off-2', now - 11 * DAY, 'Photo evidence')], notes: [], timeline: [tl(now - 14 * DAY, 'Zone Admin', 'Case created'), tl(now - 13 * DAY, 'Sana Malik', 'Status changed', 'Open -> In Progress'), tl(now - 10 * DAY, 'Sana Malik', 'Submitted for review'), tl(now - 9 * DAY, 'Super Admin', 'Closed', 'Warnings issued, signage added.')], resolution: 'Warnings issued to the operators, no-parking signage added.', closedAt: now - 9 * DAY },
    { id: 'CASE-005', title: 'Unregistered van near F-8 market', type: 'Suspicious activity', description: 'Citizen report of an unregistered white van circling the market for several evenings.', priority: 'Medium', status: 'Open', zoneId: 'zone-b', createdBy: 'u-zone-b', createdAt: now - 6 * HOUR, assignedTo: null, linkedAlertIds: [], linkedReportIds: ['RPT-001'], linkedDetectionIds: [], evidence: [], notes: [], timeline: [tl(now - 6 * HOUR, 'Hamza Ali', 'Case created')], resolution: '' },
    { id: 'CASE-006', title: 'Truck evading toll, Faisalabad', type: 'Traffic violation', description: 'Truck FSD-8843 repeatedly detected on restricted route.', priority: 'Medium', status: 'In Progress', zoneId: 'zone-d', createdBy: 'u-super', createdAt: now - 2 * DAY, assignedTo: 'u-off-2', linkedAlertIds: [], linkedReportIds: [], linkedDetectionIds: [], evidence: [], notes: [], timeline: [tl(now - 2 * DAY, 'Super Admin', 'Case created'), tl(now - 2 * DAY + HOUR, 'Super Admin', 'Assigned', 'Assigned to Sana Malik'), tl(now - DAY, 'Sana Malik', 'Status changed', 'Open -> In Progress')], resolution: '' },
  ];
  const rwpAlert = alerts.find((a) => a.plate === 'RWP-9012' && a.status === 'Escalated');
  cases[1].linkedAlertIds = rwpAlert ? [rwpAlert.id] : [];

  const reports = [
    { id: 'RPT-001', kind: 'suspicious', ts: now - 7 * HOUR, zoneId: 'zone-b', plate: 'ISB-7099', description: 'White van without number plate parked near the market for three nights.', location: 'F-8 Markaz', status: 'Linked to Case', citizen: { name: 'Hira Tariq', cnic: '35202-1234567-1', phone: '0311-7654321' }, evidence: ['van-front.jpg', 'van-rear.jpg'], caseId: 'CASE-005' },
    { id: 'RPT-002', kind: 'suspicious', ts: now - 3 * DAY, zoneId: 'zone-b', plate: 'ISB-5678', description: 'Black sedan speeding away from the shop after the incident.', location: 'Sector G-9', status: 'Linked to Case', citizen: { name: 'Usman Raza', cnic: '61101-7654321-9', phone: '0322-1234567' }, evidence: ['dashcam.mp4'], caseId: 'CASE-001' },
    { id: 'RPT-003', kind: 'lost_stolen', ts: now - 3 * DAY, zoneId: 'zone-a', plate: 'LHR-4012', reportType: 'Stolen', description: 'Number plate removed from my SUV overnight.', location: 'Model Town', status: 'Under Review', citizen: { name: 'Ahsan Javed', cnic: '35201-9988776-3', phone: '0300-9988776' }, evidence: ['fir-copy.pdf'], caseId: null },
    { id: 'RPT-004', kind: 'complaint', ts: now - 5 * HOUR, zoneId: 'zone-a', plate: '', category: 'Illegal parking', description: 'Delivery trucks block the entire lane outside the mall every afternoon.', location: 'Liberty Market', status: 'New', voice: true, citizen: { name: 'Mariam Sheikh', cnic: '35202-5544332-8', phone: '0345-5544332' }, evidence: [], caseId: null },
    { id: 'RPT-005', kind: 'complaint', ts: now - 2 * HOUR, zoneId: 'zone-d', plate: 'FSD-8843', category: 'Reckless driving', description: 'Truck overtaking from the wrong side near D Ground.', location: 'D Ground', status: 'New', voice: false, citizen: { name: 'Zeeshan Butt', cnic: '33100-4455667-5', phone: '0321-4455667' }, evidence: ['clip.mp4'], caseId: null },
    { id: 'RPT-006', kind: 'suspicious', ts: now - 55 * MIN, zoneId: 'zone-c', plate: 'RWP-4410', description: 'Yellow van repeatedly photographing the school gate.', location: 'Saddar School Road', status: 'New', citizen: { name: 'Fatima Noor', cnic: '37405-1122334-2', phone: '0333-1122334' }, evidence: ['school-gate.jpg'], caseId: null },
    { id: 'RPT-007', kind: 'complaint', ts: now - 2 * DAY, zoneId: 'zone-c', plate: '', category: 'Road hazard', description: 'Open manhole cover on Murree Road service lane.', location: 'Murree Road', status: 'Resolved', voice: false, citizen: { name: 'Kamran Aziz', cnic: '37405-9090909-1', phone: '0300-9090909' }, evidence: ['manhole.jpg'], caseId: null },
  ];

  // ---- tamper-evident audit chain ----
  const rawLogs = [
    [now - 3 * DAY, 'u-zone-b', 'Hamza Ali', 'zone_admin', 'zone-b', 'CASE_CREATE', 'CASE-001', 'Created case "Armed robbery suspect vehicle"'],
    [now - 3 * DAY + HOUR, 'u-zone-b', 'Hamza Ali', 'zone_admin', 'zone-b', 'CASE_ASSIGN', 'CASE-001', 'Assigned to Bilal Ahmed'],
    [now - 2 * DAY, 'u-off-3', 'Bilal Ahmed', 'officer', 'zone-b', 'CASE_STATUS', 'CASE-001', 'Open -> In Progress'],
    [now - 9 * DAY, 'u-zone-a', 'Zone Admin', 'zone_admin', 'zone-a', 'WATCHLIST_ADD', 'WL-002', 'Added RWP-9012 (Stolen)'],
    [now - 5 * DAY, 'u-zone-a', 'Zone Admin', 'zone_admin', 'zone-a', 'CASE_CREATE', 'CASE-003', 'Created case "Cloned plate on LEA-2201"'],
    [now - 9 * DAY, 'u-super', 'Super Admin', 'super_admin', null, 'CASE_CLOSE', 'CASE-004', 'Closed case with resolution'],
    [now - 20 * DAY, 'u-super', 'Super Admin', 'super_admin', null, 'CAMERA_ADD', 'CAM-12', 'Registered camera "Jail Road Underpass" in Zone D'],
    [now - 30 * DAY, 'u-super', 'Super Admin', 'super_admin', null, 'ZONE_CREATE', 'zone-d', 'Created zone "Zone D"'],
    [now - 60 * DAY, 'u-super', 'Super Admin', 'super_admin', null, 'USER_CREATE', 'u-zone-a', 'Provisioned zone admin account'],
  ].sort((a, b) => a[0] - b[0]);
  let prev = 'GENESIS';
  const auditLogs = rawLogs.map(([ts, userId, userName, role, zoneId, action, resource, details], i) => {
    const entry = { id: `LOG-${String(i + 1).padStart(5, '0')}`, seq: i + 1, ts, userId, userName, role, zoneId, action, resource, details, ip: '10.0.0.' + (10 + i), prevHash: prev };
    entry.hash = chainHash(entry);
    prev = entry.hash;
    return entry;
  }).reverse();

  const settings = {
    retention: { detections: 90, caseExtraDays: 180, reports: 365, auditLogs: 730 },
    anonymization: { cnic: true, phone: true, citizenName: false },
    permissions: JSON.parse(JSON.stringify(DEFAULT_PERMISSIONS)),
    lastPurge: null,
  };
  const consents = [
    { id: 'CON-001', citizen: 'Hira Tariq', cnic: '35202-1234567-1', purpose: 'Report submission & follow-up', grantedAt: now - 7 * HOUR, status: 'Active' },
    { id: 'CON-002', citizen: 'Ahsan Javed', cnic: '35201-9988776-3', purpose: 'Vehicle monitoring notifications', grantedAt: now - 20 * DAY, status: 'Active' },
    { id: 'CON-003', citizen: 'Usman Raza', cnic: '61101-7654321-9', purpose: 'Report submission & follow-up', grantedAt: now - 3 * DAY, status: 'Active' },
    { id: 'CON-004', citizen: 'Kamran Aziz', cnic: '37405-9090909-1', purpose: 'Complaint tracking', grantedAt: now - 2 * DAY, status: 'Revoked' },
  ];

  const notifications = [
    { id: 'NT-1', ts: now - 4 * MIN, type: 'alert', title: 'Watchlist hit: ISB-5678', body: 'Detected at CAM-04 (Zone B)', link: 'alerts', audience: { roles: ['super_admin', 'zone_admin'], zoneId: 'zone-b' }, readBy: [] },
    { id: 'NT-2', ts: now - 35 * MIN, type: 'case', title: 'New case assigned: CASE-002', body: 'Stolen red sedan, Saddar', link: 'cases/CASE-002', audience: { roles: ['officer'], userId: 'u-off-1' }, readBy: [] },
  ];

  return {
    zones, cameras, users, watchlist, alerts, detections, cases, reports, auditLogs, settings, consents, notifications,
    edgeBuffer: {}, // counters hold the LAST id used, so the next record gets the following number
    seq: { alert: n - 1, case: cases.length, evidence: 4, report: reports.length, watch: watchlist.length, audit: auditLogs.length, note: 2, consent: consents.length, user: users.length, camera: cameras.length, zone: zones.length, notif: notifications.length },
  };
};
