// Zone Admin: everything scoped to ONE zone, with the acknowledge-or-escalate queue front and centre.
import { Row, Col } from 'antd';
import {
  VideoCameraOutlined, AlertOutlined, FileOutlined, InboxOutlined, ClockCircleOutlined, FundProjectionScreenOutlined,
  ThunderboltOutlined, RiseOutlined, HistoryOutlined,
} from '@ant-design/icons';
import { StatCard, Card, CardHead, ViewAll, Pill, PageTop } from '../../components/ui/Card';
import { LatestDetection, AlertRows, RecentDetections, VehicleAttributes, CameraStatusGrid, CasePipeline, ActivityFeed } from '../shared/dashParts';
import ColumnChart from '../../components/charts/ColumnChart';
import { useScoped, useNow, useRoleNav, useRate, useDetectionsToday } from '../../hooks/useData';
import useDataStore from '../../store/dataStore';

const ZoneAdminDashboard = () => {
  const nav = useRoleNav();
  const { user, cameras, alerts, cases, detections, reports, zones, auditLogs } = useScoped();
  const watchlist = useDataStore((s) => s.watchlist);
  const now = useNow(5000);
  const rate = useRate(detections);
  const zone = zones.length === 1 ? zones[0] : null;
  const awaiting = alerts.filter((a) => a.status === 'New');
  const active = alerts.filter((a) => a.status !== 'Closed');
  const escalated = alerts.filter((a) => a.status === 'Escalated');
  const openCases = cases.filter((c) => c.status !== 'Closed');
  const newReports = reports.filter((r) => r.status === 'New');
  const online = cameras.filter((c) => c.status === 'online').length;
  const startOfDay = new Date(now).setHours(0, 0, 0, 0);
  const today = detections.filter((d) => d.ts >= startOfDay);
  const todayCount = useDetectionsToday(detections);
  const hitsToday = today.filter((d) => d.watchlistHit).length;

  // detections per 10-minute bucket (last hour) for this zone
  const buckets = Array.from({ length: 6 }, (_, i) => now - (5 - i) * 600000);
  const perBucket = buckets.map((t) => detections.filter((d) => d.ts >= t - 300000 && d.ts < t + 300000).length);
  const labels = buckets.map((t) => new Date(t).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }));
  const watchPlates = new Set(watchlist.filter((w) => w.status === 'Active').map((w) => w.plate));

  return (
    <div>
      <PageTop
        title={zones.length === 1 ? `${zones[0].name} Operations` : `Operations in ${zones.length} zones`}
        sub={`${zone?.area ? `${zone.area}. ` : ''}You only see data from your own zones. Alerts that nobody acknowledges are escalated automatically.`}
        right={(
          <>
            {zone && <Pill tone="neutral">Speed limit {zone.thresholds.speedLimit} km/h</Pill>}
            {zone && <Pill tone="neutral">Min. confidence {zone.thresholds.minConfidence}%</Pill>}
            <Pill tone={hitsToday ? 'danger' : 'neutral'} dot={!!hitsToday}>{hitsToday} watchlist hit{hitsToday === 1 ? '' : 's'} today</Pill>
          </>
        )}
      />

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} md={8} xxl={4}><StatCard title="Zone Cameras" value={online} suffix={`/ ${cameras.length}`} icon={<VideoCameraOutlined />} tone={online === cameras.length ? 'success' : 'warning'} hint={`${cameras.length - online} offline or degraded`} onClick={() => nav('live-monitor')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Detections Today" value={todayCount} icon={<ThunderboltOutlined />} hint={`${rate} in the last minute`} onClick={() => nav('live-monitor')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Active Alerts" value={active.length} icon={<AlertOutlined />} tone="danger" hint={`${awaiting.length} awaiting acknowledgement`} hintTone={awaiting.length ? 'danger' : undefined} onClick={() => nav('alerts')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Escalated Alerts" value={escalated.length} icon={<RiseOutlined />} tone="warning" hint="sent to the super admin" onClick={() => nav('alerts')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="Pending Cases" value={openCases.length} icon={<FileOutlined />} tone="purple" hint={`${openCases.filter((c) => !c.assignedTo).length} unassigned`} onClick={() => nav('cases')} /></Col>
        <Col xs={12} md={8} xxl={4}><StatCard title="New Citizen Reports" value={newReports.length} icon={<InboxOutlined />} tone="neutral" hint="from the app and website" onClick={() => nav('reports')} /></Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={15}>
          <Card>
            <CardHead icon={<ClockCircleOutlined />} title="Awaiting Acknowledgement" right={<ViewAll onClick={() => nav('alerts')} />} sub="Acknowledge, escalate or dismiss. The timer shows the time left before automatic escalation." />
            <AlertRows alerts={awaiting} limit={5} showAck onOpen={() => nav('alerts')} />
          </Card>
        </Col>
        <Col xs={24} xl={9}><LatestDetection detections={detections} onViewAll={() => nav('live-monitor')} title="Latest in Your Zone" /></Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} lg={12} xl={8}>
          <Card>
            <CardHead icon={<FundProjectionScreenOutlined />} title="Zone Traffic" sub="Plate reads per 10 minutes over the last hour." />
            <ColumnChart labels={labels} values={perBucket} max={Math.max(4, ...perBucket)} unit="Reads: " width={340} height={210} ariaLabel="Plate reads per 10 minutes" />
          </Card>
        </Col>
        <Col xs={24} lg={12} xl={8}>
          <Card>
            <CardHead icon={<FileOutlined />} title="Case Pipeline" right={<ViewAll onClick={() => nav('cases')} />} sub="Cases in your zone by stage." />
            <CasePipeline cases={cases} onClick={() => nav('cases')} />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card>
            <CardHead icon={<HistoryOutlined />} title="Recent Zone Activity" right={user.permissions?.['audit-logs'] && <ViewAll onClick={() => nav('audit-logs')}>Audit logs</ViewAll>} />
            <ActivityFeed logs={auditLogs.filter((l) => l.role !== 'system' || l.zoneId === user.zoneId)} limit={5} />
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={14}>
          <Card>
            <CardHead icon={<VideoCameraOutlined />} title="Camera Status" right={<ViewAll onClick={() => nav('live-monitor')}>Live monitor</ViewAll>} />
            <CameraStatusGrid cameras={cameras} />
          </Card>
        </Col>
        <Col xs={24} xl={10}><VehicleAttributes detections={detections.slice(0, 80)} /></Col>
      </Row>

      <RecentDetections detections={detections.map((d) => ({ ...d, watchlistHit: d.watchlistHit || watchPlates.has(d.plate) }))} limit={8} onViewAll={() => nav('live-monitor')} />
    </div>
  );
};

export default ZoneAdminDashboard;
