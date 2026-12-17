// Super Admin: the whole system at a glance: zones, devices, detections, alerts, cases, health and admin activity.
import { Row, Col, Progress, Button } from 'antd';
import {
  VideoCameraOutlined, AlertOutlined, FileOutlined, CheckCircleOutlined, HeartOutlined, ApartmentOutlined,
  CloudSyncOutlined, ThunderboltOutlined, WarningOutlined, HistoryOutlined, FundOutlined,
} from '@ant-design/icons';
import { StatCard, Card, CardHead, ViewAll, PageTop } from '../../components/ui/Card';
import BarList from '../../components/charts/BarList';
import { LatestDetection, AlertsOverview, AlertRows, RecentDetections, VehicleAttributes, CameraStatusGrid, ActivityFeed } from '../shared/dashParts';
import { useScoped, useSystemHealth, useNow, useRate, useRoleNav, useDetectionsToday } from '../../hooks/useData';
import { HEALTH_REFRESH_SEC } from '../../config';
import { COLORS } from '../../theme';

const Meter = ({ label, value, unit = '%', warn = 75 }) => (
  <div>
    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 4 }}>
      <span style={{ color: 'var(--text-2)' }}>{label}</span>
      <b className="num" style={{ color: value > warn ? 'var(--warning)' : 'var(--text)' }}>{value == null ? '–' : `${value}${unit}`}</b>
    </div>
    <Progress percent={unit === '%' ? value : Math.min(100, value / 5)} showInfo={false} size="small" strokeColor={value > warn ? COLORS.dotWarning : COLORS.primary} />
  </div>
);

const SuperAdminDashboard = () => {
  const nav = useRoleNav();
  const { cameras, alerts, cases, detections, zones, auditLogs } = useScoped();
  const health = useSystemHealth();
  const now = useNow(1000);
  const rate = useRate(detections);
  const openAlerts = alerts.filter((a) => a.status !== 'Closed');
  const escalated = openAlerts.filter((a) => a.status === 'Escalated').length;
  const pendingCases = cases.filter((c) => c.status !== 'Closed');
  const resolved = cases.filter((c) => c.status === 'Closed');
  const resolvedWeek = resolved.filter((c) => c.closedAt && now - c.closedAt < 7 * 86400000).length;
  const online = cameras.filter((c) => c.status === 'online').length;
  const bad = cameras.filter((c) => c.status !== 'online');
  const today = useDetectionsToday(detections);
  const cutoff = now - 60 * 60000;
  const zoneActivity = zones.map((z) => ({ name: `${z.name} · ${z.area.split(' - ')[1] || z.area}`, value: detections.filter((d) => d.zoneId === z.id && d.ts > cutoff).length, color: z.color }));
  const adminLogs = auditLogs.filter((l) => l.role !== 'system');

  return (
    <div>
      <PageTop title="System Overview" sub={`All ${zones.length} zones and ${cameras.length} cameras. Figures update live as detections arrive.`}
        right={<Button icon={<VideoCameraOutlined />} onClick={() => nav('live-monitor')}>Open live monitor</Button>} />

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={8} xxl={4}><StatCard title="Registered Zones" value={zones.length} icon={<ApartmentOutlined />} hint={`${cameras.length} cameras assigned`} onClick={() => nav('zones')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Cameras Online" value={online} suffix={`/ ${cameras.length}`} icon={<VideoCameraOutlined />} tone={bad.length ? 'warning' : 'success'} hint={`${health.cams.offline} offline · ${health.cams.degraded} degraded`} hintTone={health.cams.offline ? 'danger' : undefined} onClick={() => nav('zones')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Detections Today" value={today} icon={<ThunderboltOutlined />} hint={`${rate} in the last minute · since local midnight`} onClick={() => nav('live-monitor')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Active Alerts" value={openAlerts.length} icon={<AlertOutlined />} tone="danger" hint={`${escalated} escalated to you`} hintTone={escalated ? 'warning' : undefined} onClick={() => nav('alerts')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Pending Cases" value={pendingCases.length} icon={<FileOutlined />} tone="warning" hint={`${cases.filter((c) => c.status === 'Under Review').length} awaiting your review`} onClick={() => nav('cases')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Resolved Cases" value={resolved.length} icon={<CheckCircleOutlined />} tone="success" hint={`${resolvedWeek} closed this week`} onClick={() => nav('cases')} /></Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={15}><AlertsOverview alerts={alerts} onViewAll={() => nav('alerts')} /></Col>
        <Col xs={24} xl={9}>
          <Card>
            <CardHead icon={<HeartOutlined />} title="System Health" sub={`Refreshes every ${HEALTH_REFRESH_SEC}s · ${health.at ? `updated ${Math.max(0, Math.round((now - health.at) / 1000))}s ago` : 'loading…'}`} />
            <div style={{ display: 'grid', gap: 14 }}>
              <Meter label="Server CPU" value={health.cpu} />
              <Meter label="Memory" value={health.mem} />
              <Meter label="API response time" value={health.api} unit=" ms" warn={400} />
              <div>
                <div style={{ fontSize: 13, color: 'var(--text-2)', marginBottom: 8 }}>Camera connectivity</div>
                <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
                  {[['Online', health.cams.online, 'success'], ['Degraded', health.cams.degraded, 'warning'], ['Offline', health.cams.offline, 'danger']].map(([k, n, tone]) => (
                    <div key={k} style={{ padding: '8px 10px', borderRadius: 8, border: '1px solid var(--border)', background: 'var(--surface-2)' }}>
                      <div className="num" style={{ fontSize: 20, fontWeight: 600, color: `var(--${tone})` }}>{n}</div>
                      <div className="card-sub" style={{ fontSize: 12 }}>{k}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} lg={12} xl={8}>
          <Card>
            <CardHead icon={<FundOutlined />} title="Zone Activity" sub="Plate reads per zone in the last hour, with device and alert status." />
            <BarList items={zoneActivity} colorFor={(i) => i.color} />
            <div style={{ marginTop: 20, borderTop: '1px solid var(--border)' }}>
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 90px 80px', gap: 8, padding: '10px 0 6px', fontSize: 11.5, fontWeight: 600, color: 'var(--muted)', textTransform: 'uppercase', letterSpacing: '.04em' }}>
                <span>Zone</span><span style={{ textAlign: 'right' }}>Cameras</span><span style={{ textAlign: 'right' }}>Alerts</span>
              </div>
              {zones.map((z) => {
                const zc = cameras.filter((c) => c.zoneId === z.id);
                const za = openAlerts.filter((a) => a.zoneId === z.id).length;
                return (
                  <div key={z.id} style={{ display: 'grid', gridTemplateColumns: '1fr 90px 80px', gap: 8, padding: '7px 0', fontSize: 13, borderTop: '1px solid var(--border)' }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, color: 'var(--text)' }}><span className="dot" style={{ background: z.color }} />{z.name}</span>
                    <span className="num" style={{ textAlign: 'right', color: 'var(--text-2)' }}>{zc.filter((c) => c.status === 'online').length} / {zc.length}</span>
                    <span className="num" style={{ textAlign: 'right', color: za ? 'var(--danger)' : 'var(--muted)', fontWeight: za ? 600 : 400 }}>{za}</span>
                  </div>
                );
              })}
            </div>
          </Card>
        </Col>
        <Col xs={24} lg={12} xl={8}><VehicleAttributes detections={detections.slice(0, 120)} /></Col>
        <Col xs={24} xl={8}>
          <Card>
            <CardHead icon={<CloudSyncOutlined />} title="Device Health" right={<ViewAll onClick={() => nav('zones')}>Manage devices</ViewAll>}
              sub={bad.length ? `${bad.length} camera${bad.length > 1 ? 's' : ''} need${bad.length > 1 ? '' : 's'} attention. Offline cameras keep detecting on edge hardware and sync on reconnect.` : 'All cameras are online.'} />
            <CameraStatusGrid cameras={bad.length ? bad : cameras.slice(0, 4)} />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={14}>
          <Card>
            <CardHead icon={<WarningOutlined />} title="Active Alerts" right={<ViewAll onClick={() => nav('alerts')} />} sub="Most recent open alerts across all zones." />
            <AlertRows alerts={openAlerts} limit={6} onOpen={() => nav('alerts')} />
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card>
            <CardHead icon={<HistoryOutlined />} title="Recent Administrative Activity" right={<ViewAll onClick={() => nav('audit-logs')}>Audit logs</ViewAll>} />
            <ActivityFeed logs={adminLogs} limit={7} />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={9}><LatestDetection detections={detections} onViewAll={() => nav('live-monitor')} /></Col>
        <Col xs={24} xl={15}><RecentDetections detections={detections} limit={6} cols={1} onViewAll={() => nav('live-monitor')} /></Col>
      </Row>
    </div>
  );
};

export default SuperAdminDashboard;
