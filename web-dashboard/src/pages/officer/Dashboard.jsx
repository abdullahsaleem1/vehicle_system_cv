// Officer: my assigned work only. No camera network, no system-wide alerts (NFR-07).
import { Row, Col, Button, Timeline } from 'antd';
import {
  FileSearchOutlined, PlayCircleOutlined, AuditOutlined, ExclamationCircleOutlined, UnorderedListOutlined, HistoryOutlined,
  AimOutlined, EnvironmentOutlined, SyncOutlined, UserOutlined,
} from '@ant-design/icons';
import { StatCard, Card, CardHead, ViewAll, EmptyState, Pill, PageTop } from '../../components/ui/Card';
import { CaseStatusTag, PriorityTag, VehicleChip } from '../../components/ui/Tags';
import { ActivityFeed } from '../shared/dashParts';
import { useScoped, useNow, useLookups, useUserName, useRoleNav, useAction } from '../../hooks/useData';
import useDataStore from '../../store/dataStore';
import { caseService } from '../../services/dataService';
import { fmtDateTime, timeAgo } from '../../utils/format';

const RANK = { Critical: 0, High: 1, Medium: 2, Low: 3 };
const NEEDS_ACTION = ['Open', 'Re-opened'];

const OfficerDashboard = () => {
  const nav = useRoleNav();
  const { user, cases, auditLogs } = useScoped();
  const allDetections = useDataStore((s) => s.detections);
  const alerts = useDataStore((s) => s.alerts);
  const watchlist = useDataStore((s) => s.watchlist);
  const { zoneName, camName } = useLookups();
  const nameOf = useUserName();
  const [run, busy] = useAction();
  useNow(5000);

  const active = cases.filter((c) => c.status !== 'Closed');
  const byStatus = (s) => cases.filter((c) => c.status === s).length;
  const needsAction = cases.filter((c) => NEEDS_ACTION.includes(c.status));
  const queue = [...active].sort((a, b) => RANK[a.priority] - RANK[b.priority] || b.createdAt - a.createdAt);
  const next = queue.find((c) => NEEDS_ACTION.includes(c.status)) || queue[0];
  const lastTouch = (c) => Math.max(c.createdAt, ...c.timeline.map((t) => t.at));
  const recentlyUpdated = [...cases].sort((a, b) => lastTouch(b) - lastTouch(a)).slice(0, 5);

  // plates I am responsible for: from my watchlist entries and the alerts linked to my cases
  const myWatch = watchlist.filter((w) => w.officerId === user.id && w.status === 'Active');
  const caseAlertIds = new Set(cases.flatMap((c) => c.linkedAlertIds));
  const linkedAlerts = alerts.filter((a) => caseAlertIds.has(a.id));
  const vehicles = [
    ...myWatch.map((w) => ({ key: w.id, plate: w.plate, label: `Watchlist · ${w.reason}` })),
    ...linkedAlerts.filter((a) => !myWatch.some((w) => w.plate === a.plate)).map((a) => ({ key: a.id, plate: a.plate, label: `Linked alert · ${a.reason}` })),
  ].map((v) => ({ ...v, last: allDetections.find((d) => d.plate === v.plate) }));

  const caseActivity = cases.flatMap((c) => c.timeline.map((t) => ({ ...t, caseId: c.id }))).sort((a, b) => b.at - a.at).slice(0, 6);
  const myLogs = auditLogs.filter((l) => l.userId === user.id);

  const startCase = (c) => run(() => caseService.start(c.id), { success: 'Investigation started', key: c.id }).then((r) => r.ok && nav(`cases/${c.id}`));

  return (
    <div>
      <PageTop title={`Welcome, ${user.name}`} sub={`Field Officer${user.zoneId ? ` · ${zoneName(user.zoneId)}` : ''}. Your assigned cases, the vehicles you are responsible for and your recent activity.`}
        right={<Button type="primary" icon={<FileSearchOutlined />} onClick={() => nav('cases')}>My cases</Button>} />

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} xl={6}><StatCard title="Assigned Cases" value={active.length} icon={<FileSearchOutlined />} hint={`${byStatus('Closed')} resolved in total`} onClick={() => nav('cases')} /></Col>
        <Col xs={12} xl={6}><StatCard title="Requires Action" value={needsAction.length} icon={<ExclamationCircleOutlined />} tone="danger" hint="open or re-opened, not started" hintTone={needsAction.length ? 'danger' : undefined} onClick={() => nav('cases')} /></Col>
        <Col xs={12} xl={6}><StatCard title="Pending Investigation" value={byStatus('In Progress')} icon={<PlayCircleOutlined />} tone="primary" hint="in progress" onClick={() => nav('cases')} /></Col>
        <Col xs={12} xl={6}><StatCard title="Under Review" value={byStatus('Under Review')} icon={<AuditOutlined />} tone="purple" hint="awaiting senior review" onClick={() => nav('cases')} /></Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={15}>
          <Card>
            <CardHead icon={<FileSearchOutlined />} title="My Case Queue" right={<ViewAll onClick={() => nav('cases')} />} sub="Highest priority first. Select a case to add notes and evidence." />
            {queue.length === 0 && <EmptyState title="No cases assigned to you" sub="New assignments appear here and in your notifications." />}
            {queue.slice(0, 6).map((c) => (
              <div key={c.id} className="pill-row" style={{ gridTemplateColumns: '84px minmax(0,1fr) auto auto 76px', cursor: 'pointer', paddingLeft: 14 }} onClick={() => nav(`cases/${c.id}`)}>
                <b className="mono" style={{ color: 'var(--text)', fontSize: 12.5 }}>{c.id}</b>
                <span style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis', color: 'var(--text)' }}>{c.title}</span>
                <PriorityTag priority={c.priority} />
                <span className="hide-xs"><CaseStatusTag status={c.status} /></span>
                <span className="num" style={{ color: 'var(--muted)', textAlign: 'right', fontSize: 12 }}>{timeAgo(c.createdAt)}</span>
              </div>
            ))}
          </Card>
        </Col>
        <Col xs={24} xl={9}>
          <Card style={{ display: 'flex', flexDirection: 'column', borderTop: '3px solid var(--primary)' }}>
            <CardHead icon={<AimOutlined />} title="Your Next Action" />
            {!next ? <EmptyState title="You are all caught up" /> : (
              <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 10 }}>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}><b className="mono" style={{ color: 'var(--muted)' }}>{next.id}</b><PriorityTag priority={next.priority} /><CaseStatusTag status={next.status} /></div>
                <div style={{ color: 'var(--text)', fontSize: 17, fontWeight: 600 }}>{next.title}</div>
                <div className="card-sub" style={{ fontSize: 13 }}>{next.description}</div>
                <div className="card-sub"><EnvironmentOutlined /> {zoneName(next.zoneId)} · opened {fmtDateTime(next.createdAt)}</div>
                <div style={{ flex: 1 }} />
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                  {NEEDS_ACTION.includes(next.status) && <Button type="primary" icon={<PlayCircleOutlined />} loading={busy === next.id} onClick={() => startCase(next)}>Start investigation</Button>}
                  <Button onClick={() => nav(`cases/${next.id}`)}>Open case</Button>
                </div>
              </div>
            )}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={24} xl={14}>
          <Card>
            <CardHead icon={<UnorderedListOutlined />} title="Vehicles I'm Tracking" sub="Plates from your watchlist entries and the alerts linked to your cases. Sightings update live." />
            {vehicles.length === 0 && <EmptyState title="No tracked vehicles" sub="Plates you are responsible for will appear here." />}
            {vehicles.map((v) => (
              <div key={v.key} className="pill-row" style={{ gridTemplateColumns: 'minmax(0,1fr) minmax(0,1fr) minmax(0,1.3fr)', paddingLeft: 14 }}>
                <span style={{ minWidth: 0 }}><span className="plate-text">{v.plate}</span><div className="card-sub" style={{ fontSize: 11.5 }}>{v.label}</div></span>
                <span style={{ minWidth: 0, overflow: 'hidden' }}>{v.last ? <VehicleChip color={v.last.color} type={v.last.type} name={v.last.name} /> : <span className="card-sub">No sighting yet</span>}</span>
                <span style={{ textAlign: 'right', fontSize: 12.5, minWidth: 0 }}>
                  {v.last ? <><span style={{ color: 'var(--text-2)' }}>Last seen at {camName(v.last.cameraId)}</span><div className="card-sub" style={{ fontSize: 11.5 }}>{zoneName(v.last.zoneId)} · {timeAgo(v.last.ts)}</div></> : <Pill tone="neutral">Not seen recently</Pill>}
                </span>
              </div>
            ))}
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card>
            <CardHead icon={<SyncOutlined />} title="Recently Updated Cases" />
            {recentlyUpdated.length === 0 ? <EmptyState title="No cases yet" /> : recentlyUpdated.map((c) => {
              const last = [...c.timeline].sort((a, b) => b.at - a.at)[0];
              return (
                <div key={c.id} className="pill-row" style={{ gridTemplateColumns: 'minmax(0,1fr) auto', cursor: 'pointer', paddingLeft: 14 }} onClick={() => nav(`cases/${c.id}`)}>
                  <span style={{ minWidth: 0 }}>
                    <span style={{ color: 'var(--text)', fontWeight: 500 }}>{c.title}</span>
                    <div className="card-sub" style={{ fontSize: 12 }}>{last ? `${last.action}${last.detail ? ` · ${last.detail}` : ''}` : 'Created'} · {timeAgo(lastTouch(c))}</div>
                  </span>
                  <CaseStatusTag status={c.status} />
                </div>
              );
            })}
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={12}>
          <Card>
            <CardHead icon={<HistoryOutlined />} title="Case Activity" sub="Latest events across your cases." />
            {caseActivity.length === 0 ? <EmptyState title="No activity yet" /> : (
              <Timeline items={caseActivity.map((a) => ({
                content: <div style={{ fontSize: 13 }}><span style={{ color: 'var(--text)', fontWeight: 500 }}>{a.action}</span> <span className="card-sub">· {a.caseId}</span><div className="card-sub" style={{ fontSize: 12 }}>{a.detail ? `${a.detail} · ` : ''}{nameOf(a.by) === a.by ? a.by : nameOf(a.by)} · {timeAgo(a.at)}</div></div>,
              }))} />
            )}
          </Card>
        </Col>
        <Col xs={24} xl={12}>
          <Card>
            <CardHead icon={<UserOutlined />} title="My Activity History" sub="Your own actions from the audit trail." />
            <ActivityFeed logs={myLogs} limit={6} empty="No recorded actions yet" />
          </Card>
        </Col>
      </Row>
    </div>
  );
};

export default OfficerDashboard;
