// Building blocks reused by the three role dashboards. Each dashboard decides WHICH blocks to show and with WHICH data.
import { useState } from 'react';
import { Segmented, Button, Progress, Tooltip, Timeline } from 'antd';
import {
  LeftOutlined, RightOutlined, EnvironmentOutlined, ClockCircleOutlined, CameraOutlined, WarningOutlined, ThunderboltOutlined,
  AlertOutlined, CheckOutlined, CarOutlined, CloudSyncOutlined,
} from '@ant-design/icons';
import { Card, CardHead, ViewAll, Pill, EmptyState } from '../../components/ui/Card';
import { SeverityTag, AlertStatusTag, VehicleChip, ConfidenceBar } from '../../components/ui/Tags';
import PlateBadge from '../../components/charts/PlateBadge';
import ColumnChart from '../../components/charts/ColumnChart';
import BarList from '../../components/charts/BarList';
import Donut from '../../components/charts/Donut';
import DetectionRow from '../../components/common/DetectionRow';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import { useLookups, useNow, useAction, useUserName, distribution } from '../../hooks/useData';
import { alertService } from '../../services/dataService';
import { colorHex, VEHICLE_COLORS, CAMERA_STATUS_STYLE, CASE_STATUS_STYLE, SEVERITY } from '../../data/constants';
import { timeAgo } from '../../utils/format';
import { ALERT_ESCALATION_MIN } from '../../config';
import { TONES } from '../../theme';

// ---------- latest detection (steps through the most recent reads, with vehicle attributes) ----------
export const LatestDetection = ({ detections, onViewAll, title = 'Latest Detection' }) => {
  const [slide, setSlide] = useState(0);
  const [open, setOpen] = useState(null);
  const { zoneName } = useLookups();
  useNow(3000);
  const recent = detections.slice(0, 8);
  const cur = recent[Math.min(slide, recent.length - 1)];
  const next = () => setSlide((s) => (s + 1) % recent.length);
  const prev = () => setSlide((s) => (s - 1 + recent.length) % recent.length);
  const info = (icon, text) => (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, fontSize: 12.5, color: 'var(--text-2)' }}><span style={{ color: 'var(--subtle)' }}>{icon}</span>{text}</span>
  );
  const flagged = cur && (cur.watchlistHit || cur.clone);
  return (
    <Card style={{ display: 'flex', flexDirection: 'column' }}>
      <CardHead icon={<CameraOutlined />} title={title} right={onViewAll && <ViewAll onClick={onViewAll}>Live monitor</ViewAll>} />
      {!cur ? <EmptyState title="Waiting for the first detection" sub="Cameras are online and scanning." /> : (
        <>
          <div style={{ flex: 1, minHeight: 170, display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, padding: '14px 0', borderRadius: 8, background: 'var(--surface-2)', border: '1px solid var(--border)', paddingInline: 12 }}>
            <button type="button" className="arrow-btn" onClick={prev} aria-label="Previous read"><LeftOutlined /></button>
            <div key={cur.id} className="slide-in" data-help="One sighting" role="button" tabIndex={0} style={{ textAlign: 'center', cursor: 'pointer', minWidth: 0 }} onClick={() => setOpen(cur)} onKeyDown={(e) => e.key === 'Enter' && setOpen(cur)}>
              {cur.plate ? <PlateBadge plate={cur.plate} size={0.92} /> : <Pill tone="warning" style={{ fontSize: 14, padding: '8px 16px' }}>Plate unreadable · Re-ID {cur.reidMatch}</Pill>}
              <div style={{ marginTop: 12 }}><VehicleChip color={cur.color} type={cur.type} name={cur.name} /></div>
              <div className="card-sub" style={{ marginTop: 4 }}>{Math.min(slide, recent.length - 1) + 1} of {recent.length} recent reads</div>
            </div>
            <button type="button" className="arrow-btn" onClick={next} aria-label="Next read"><RightOutlined /></button>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 10, paddingTop: 14 }}>
            {info(<EnvironmentOutlined />, zoneName(cur.zoneId))}
            {info(<CameraOutlined />, cur.cameraId)}
            {info(<ClockCircleOutlined />, timeAgo(cur.ts))}
            <ConfidenceBar value={cur.confidence} />
            <Pill tone={flagged ? 'danger' : 'success'} dot>{cur.watchlistHit ? 'Watchlist' : cur.clone ? 'Possible clone' : 'Clear'}</Pill>
          </div>
        </>
      )}
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </Card>
  );
};

// ---------- alerts trend (recomputed live from the alert list) ----------
export const AlertsOverview = ({ alerts, onViewAll }) => {
  const [range, setRange] = useState('Week');
  const now = useNow(30000);
  const d0 = new Date(now); d0.setHours(0, 0, 0, 0);
  let labels; let values; let caption;
  if (range === 'Week') {
    const days = Array.from({ length: 7 }, (_, i) => d0.getTime() - (6 - i) * 86400000);
    labels = days.map((t) => new Date(t).toLocaleDateString('en-GB', { weekday: 'short' }));
    values = days.map((t) => alerts.filter((a) => a.ts >= t && a.ts < t + 86400000).length);
    caption = 'last 7 days';
  } else {
    const start = now - 11 * 3600000;
    const hrs = Array.from({ length: 6 }, (_, i) => start + i * 2 * 3600000);
    labels = hrs.map((t) => `${String(new Date(t).getHours()).padStart(2, '0')}:00`);
    values = hrs.map((t) => alerts.filter((a) => a.ts >= t && a.ts < t + 2 * 3600000).length);
    caption = 'last 12 hours';
  }
  const total = values.reduce((a, b) => a + b, 0);
  const bySev = ['high', 'medium', 'low'].map((s) => [s, alerts.filter((a) => a.severity === s && a.status !== 'Closed').length]);
  return (
    <Card>
      <CardHead icon={<AlertOutlined />} title="Alert Trend"
        right={<Segmented size="small" value={range} onChange={setRange} options={[{ value: 'Week', label: '7 days' }, { value: 'Today', label: '12 hours' }]} />} />
      <div style={{ display: 'flex', alignItems: 'baseline', gap: 10, flexWrap: 'wrap', marginBottom: 6 }}>
        <span style={{ fontSize: 26, fontWeight: 600, color: 'var(--text)' }} className="num">{total}</span>
        <span className="card-sub">alerts raised, {caption}</span>
        <span style={{ flex: 1 }} />
        {bySev.map(([s, n]) => <Pill key={s} color={SEVERITY[s].color} bg={SEVERITY[s].bg} border={SEVERITY[s].border} dot>{n} {SEVERITY[s].label.toLowerCase()} open</Pill>)}
      </div>
      <ColumnChart key={range} width={680} height={230} labels={labels} values={values} max={Math.max(4, ...values)} unit="Alerts: " ariaLabel={`Alerts per period, ${caption}`} />
      {onViewAll && <div style={{ marginTop: 6 }}><ViewAll onClick={onViewAll}>Open alert management</ViewAll></div>}
    </Card>
  );
};

// ---------- alert list rows ----------
export const AlertRows = ({ alerts, limit = 5, onOpen, showAck }) => {
  const { zoneName } = useLookups();
  const [run, busy] = useAction();
  const now = useNow(5000);
  const list = alerts.slice(0, limit);
  if (!list.length) return <EmptyState title="No active alerts" sub="New alerts appear here the moment they are raised." />;
  return list.map((a) => {
    const [fg, bg] = TONES[a.severity === 'high' ? 'danger' : a.severity === 'medium' ? 'warning' : 'primary'];
    const left = Math.max(0, ALERT_ESCALATION_MIN - Math.floor((now - a.ts) / 60000));
    return (
      <div key={a.id} className="pill-row" style={{ gridTemplateColumns: '34px minmax(0,1fr) minmax(0,0.7fr) minmax(0,1.5fr) auto', cursor: onOpen ? 'pointer' : 'default' }} onClick={() => onOpen?.(a)}>
        <span className="avatar-dot" style={{ background: bg, color: fg }}><WarningOutlined /></span>
        <span style={{ minWidth: 0 }}><span className="plate-text">{a.plate || '—'}</span><div className="card-sub" style={{ fontSize: 11.5 }}>{a.color} {a.vehicleType}</div></span>
        <span className="hide-xs" style={{ fontSize: 12.5 }}>{zoneName(a.zoneId)}</span>
        <span style={{ minWidth: 0, display: 'flex', alignItems: 'center', gap: 8 }}>
          <SeverityTag severity={a.severity} />
          <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', fontSize: 12.5, color: 'var(--text-2)' }} title={a.reason}>{a.reason}</span>
        </span>
        <span style={{ textAlign: 'right', display: 'flex', alignItems: 'center', gap: 8, justifyContent: 'flex-end' }}>
          {showAck && a.status === 'New' ? (
            <>
              <Tooltip title={`Escalates to the super admin in ${left} min unless acknowledged`}>
                <span className="num" style={{ fontSize: 12, fontWeight: 600, color: left <= 5 ? 'var(--danger)' : 'var(--muted)' }}><ClockCircleOutlined /> {left}m</span>
              </Tooltip>
              <Button size="small" type="primary" icon={<CheckOutlined />} loading={busy === a.id}
                onClick={(e) => { e.stopPropagation(); run(() => alertService.acknowledge(a.id), { success: `${a.plate} acknowledged`, key: a.id }); }}>Ack</Button>
            </>
          ) : <span className="num" style={{ color: 'var(--muted)', fontSize: 12 }}>{timeAgo(a.ts)}</span>}
        </span>
      </div>
    );
  });
};

// ---------- recent detections (with vehicle attributes) ----------
export const RecentDetections = ({ detections, limit = 6, cols = 2, onViewAll }) => {
  const [open, setOpen] = useState(null);
  const list = detections.slice(0, limit);
  return (
    <Card>
      <CardHead icon={<ThunderboltOutlined />} title="Recent Plate Reads" right={onViewAll && <ViewAll onClick={onViewAll} />} sub="Plate, colour and body type for every vehicle seen. Select a row for the full record and cross-camera path." />
      {list.length === 0 ? <EmptyState title="No detections yet" /> : (
        <div style={{ display: 'grid', gridTemplateColumns: `repeat(auto-fit, minmax(min(${cols === 1 ? 420 : 380}px, 100%), 1fr))`, columnGap: 14 }}>
          {list.map((d, i) => <DetectionRow key={d.id} det={d} fresh={i === 0} onClick={() => setOpen(d)} />)}
        </div>
      )}
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </Card>
  );
};

// ---------- vehicle attribute breakdown (FR-17) ----------
export const VehicleAttributes = ({ detections }) => {
  const types = distribution(detections, 'type');
  const colors = distribution(detections, 'color').map((c) => ({ ...c, swatch: colorHex(c.name) }));
  return (
    <Card>
      <CardHead icon={<CarOutlined />} title="Vehicle Attributes" sub={`Body type and colour of the last ${detections.length} detections (attribute CNN).`} />
      <Donut items={types} centerLabel="vehicles" />
      <div style={{ height: 1, background: 'var(--border)', margin: '18px 0 16px' }} />
      <BarList items={colors.slice(0, VEHICLE_COLORS.length)} colorFor={() => 'var(--secondary)'} />
    </Card>
  );
};

// ---------- camera status tiles ----------
export const CameraStatusGrid = ({ cameras }) => (
  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill,minmax(200px,1fr))', gap: 10 }}>
    {cameras.map((c) => {
      const st = CAMERA_STATUS_STYLE[c.status] || CAMERA_STATUS_STYLE.offline;
      return (
        <div key={c.id} style={{ padding: '10px 12px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--surface)', borderLeft: `3px solid ${st.solid}` }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 6 }}>
            <b className="mono" style={{ fontSize: 12.5, color: 'var(--text)' }}>{c.id}</b>
            <span style={{ fontSize: 11.5, color: st.color, fontWeight: 600, display: 'inline-flex', alignItems: 'center', gap: 5 }}><span className="dot" style={{ width: 6, height: 6, background: st.solid }} />{st.label}</span>
          </div>
          <div style={{ fontSize: 12.5, marginTop: 3, color: 'var(--text-2)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{c.name}</div>
          <div style={{ fontSize: 11.5, marginTop: 3, color: 'var(--muted)' }}>
            {c.status === 'offline' ? <span style={{ color: 'var(--primary)' }}><CloudSyncOutlined /> {c.edgeCache} events cached on edge</span> : `${c.fps} fps · last seen ${timeAgo(c.lastSeen)}`}
          </div>
        </div>
      );
    })}
  </div>
);

// ---------- case pipeline ----------
export const CasePipeline = ({ cases, onClick }) => {
  const total = Math.max(1, cases.length);
  return (
    <div style={{ display: 'grid', gap: 14 }}>
      {['Open', 'In Progress', 'Under Review', 'Closed'].map((s) => {
        const n = cases.filter((c) => c.status === s || (s === 'Open' && c.status === 'Re-opened')).length;
        const col = CASE_STATUS_STYLE[s].solid;
        return (
          <div key={s} style={{ cursor: onClick ? 'pointer' : 'default' }} onClick={onClick}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
              <span style={{ color: 'var(--text-2)', display: 'inline-flex', alignItems: 'center', gap: 8 }}><span className="dot" style={{ background: col }} />{s}</span>
              <b className="num" style={{ color: 'var(--text)' }}>{n}</b>
            </div>
            <Progress percent={Math.round((n / total) * 100)} showInfo={false} strokeColor={col} size="small" />
          </div>
        );
      })}
    </div>
  );
};

// ---------- audit activity feed (who did what, newest first) ----------
const ACTION_TONE = (a) => (/LOGIN_FAILED|REMOVE|DELETE|DEACTIVATE|PURGE|REJECT|DISMISS/.test(a) ? 'danger' : /ESCALATE|REOPEN|PERMISSION|SETTINGS/.test(a) ? 'warning' : /CLOSE|ACTIVATE|ACK/.test(a) ? 'success' : 'primary');
export const ActivityFeed = ({ logs, limit = 7, empty = 'No activity recorded yet' }) => {
  const nameOf = useUserName();
  useNow(10000);
  const list = logs.slice(0, limit);
  if (!list.length) return <EmptyState title={empty} />;
  return (
    <Timeline items={list.map((l) => ({
      color: TONES[ACTION_TONE(l.action)][0],
      content: (
        <div style={{ fontSize: 13, lineHeight: 1.45 }}>
          <span style={{ color: 'var(--text)', fontWeight: 500 }}>{l.details}</span>
          <div className="card-sub" style={{ fontSize: 12 }}>{l.userName || nameOf(l.userId)} · <span className="mono" style={{ fontSize: 11.5 }}>{l.action}</span> · {timeAgo(l.ts)}</div>
        </div>
      ),
    }))} />
  );
};

export { AlertStatusTag, SeverityTag };
