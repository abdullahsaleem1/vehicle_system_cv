import { useMemo, useState } from 'react';
import { Table, Select, Input, Drawer, Descriptions, Button, Space, Modal, Tag, Alert } from 'antd';
import { message } from '../../utils/toast';
import { SearchOutlined, AudioOutlined, PaperClipOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { Card, PageTop, Pill, StatusStrip } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import { VehicleChip, ReportStatusTag } from '../../components/ui/Tags';
import CameraEvidence from './CameraEvidence';
import CaseFormModal from '../../components/common/CaseFormModal';
import { useScoped, useLookups, useNow, useAction } from '../../hooks/useData';
import { reportService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { usePrivacy } from '../../hooks/usePrivacy';
import useDataStore from '../../store/dataStore'; // read-only: report data for cross-referencing
import { REPORT_KINDS, REPORT_STATUSES, REPORT_STATUS_STYLE, ROLE_BASE } from '../../data/constants';
import useRemote from '../../hooks/useRemote';
import { USE_MOCK_DATA } from '../../config';
import { can } from '../../utils/access';
import { fmtDateTime, timeAgo } from '../../utils/format';

// How long staff have left, or how late they are
const left = (due, now) => {
  const h = Math.round(Math.abs(due - now) / 3600000);
  const span = h < 1 ? 'less than an hour' : h < 48 ? `${h} h` : `${Math.round(h / 24)} days`;
  return due < now ? `${span} late` : `${span} left`;
};

const KIND_TONE = { suspicious: 'warning', lost_stolen: 'danger', complaint: 'primary' };

const Reports = () => {
  const nav = useNavigate();
  const { reports, zones, user } = useScoped();
  const detections = useDataStore((s) => s.detections);
  const alerts = useDataStore((s) => s.alerts);
  const watchlist = useDataStore((s) => s.watchlist);
  const [run, busy] = useAction();
  const { zoneName } = useLookups();
  const priv = usePrivacy();
  const now = useNow(10000);
  const isOpen = (r) => ['New', 'Under Review'].includes(r.status);
  const isLate = (r) => isOpen(r) && r.dueAt != null && r.dueAt < now;
  const figures = useRemote(() => (USE_MOCK_DATA ? null : reportService.deadlines()), [reports.length]).data;
  const [f, setF] = useState({ q: '', kind: 'all', status: 'open', zone: 'all' });
  const [sel, setSel] = useState(null);
  const [creating, setCreating] = useState(false);
  const [prompt, setPrompt] = useState(null);
  const [text, setText] = useState('');
  const [toCitizen, setToCitizen] = useState('');
  const base = ROLE_BASE[user.role];

  const rows = useMemo(() => reports.filter((r) =>
    (f.status === 'all' || (f.status === 'late' ? ['New', 'Under Review'].includes(r.status) && r.dueAt != null && r.dueAt < now : f.status === 'open' ? ['New', 'Under Review'].includes(r.status) : r.status === f.status))
    && (f.kind === 'all' || r.kind === f.kind) && (f.zone === 'all' || r.zoneId === f.zone)
    && (!f.q || `${r.id} ${r.plate} ${r.description} ${r.location}`.toLowerCase().includes(f.q.toLowerCase().trim()))
  ), [reports, f, now]);
  const r = sel ? reports.find((x) => x.id === sel) : null;

  // FR-12: automatic cross-reference of a report against surveillance data
  const xref = r && r.plate ? {
    seen: detections.filter((d) => d.plate === r.plate && d.zoneId === r.zoneId),
    alerts: alerts.filter((a) => a.plate === r.plate && a.zoneId === r.zoneId),
    watch: watchlist.find((w) => w.plate === r.plate && ['Active', 'Pending'].includes(w.status)),
  } : null;

  const doPrompt = async () => {
    if (!text.trim()) { message.warning('Please enter a note'); return; }
    const res = await run(() => reportService.setStatus(r.id, prompt === 'resolve' ? 'Resolved' : 'Rejected', text.trim(), toCitizen.trim()),
      { success: prompt === 'resolve' ? 'Report resolved' : 'Report rejected', key: 'prompt' });
    if (res.ok) { setPrompt(null); setText(''); setToCitizen(''); }
  };

  const columns = [
    { title: 'Report', dataIndex: 'id', width: 90, render: (v) => <span style={{ color: 'var(--muted)', fontSize: 12 }}>{v}</span> },
    { title: 'Type', dataIndex: 'kind', width: 170, render: (v, x) => <div><Pill tone={KIND_TONE[v]}>{REPORT_KINDS[v]}</Pill>{x.category && <div className="card-sub" style={{ fontSize: 11, marginTop: 3 }}>{x.category}</div>}</div> },
    { title: 'Details', dataIndex: 'description', render: (v, x) => <div style={{ maxWidth: 360 }}><div style={{ color: 'var(--text)', fontSize: 13 }}>{v}</div><div className="card-sub" style={{ fontSize: 11.5 }}>{x.plate && <span className="plate-text" style={{ fontSize: 11.5 }}>{x.plate} · </span>}{x.location}</div></div> },
    { title: 'Zone', dataIndex: 'zoneId', width: 90, render: (v) => zoneName(v) },
    { title: 'Received', dataIndex: 'ts', width: 100, sorter: (a, b) => a.ts - b.ts, defaultSortOrder: 'descend', render: (v) => <span style={{ color: 'var(--muted)', fontSize: 12.5 }}>{timeAgo(v)}</span> },
    { title: 'Status', dataIndex: 'status', width: 130, render: (v, x) => <div><ReportStatusTag status={v} />{isOpen(x) && x.dueAt != null && <div style={{ fontSize: 11.5, marginTop: 3, color: isLate(x) ? 'var(--danger)' : 'var(--muted)', fontWeight: isLate(x) ? 600 : 400 }}>{left(x.dueAt, now)}</div>}{x.reopened && isOpen(x) && <div className="card-sub" style={{ fontSize: 11 }}>Not solved, says the citizen</div>}</div> },
  ];

  return (
    <div>
      <PageTop title="Citizen Reports" sub="Suspicious-vehicle reports, lost or stolen plates and traffic complaints sent from the citizen app and website. Reports are cross-referenced with surveillance data automatically." />
      <StatusStrip active={f.status} onSelect={(st) => setF({ ...f, status: f.status === st ? 'open' : st })}
        items={REPORT_STATUSES.map((st) => ({ key: st, label: st, color: REPORT_STATUS_STYLE[st].solid, value: reports.filter((x) => x.status === st).length }))} />
      {figures && (
        <p className="card-sub" style={{ margin: '0 0 12px' }}>
          {figures.late ? <a onClick={() => setF({ ...f, status: 'late' })}>{figures.late} late</a> : 'Nothing is late'}.
          {figures.answered > 0 && ` In the last ${figures.days} days, ${figures.answered_in_time} of ${figures.answered} were answered in time. A typical answer took ${figures.median_hours} hours.`}
        </p>
      )}
      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search reports" style={{ width: 220 }} value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <Select aria-label="Filter by status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 160 }} options={[{ value: 'open', label: 'Needs attention' }, ...(USE_MOCK_DATA ? [] : [{ value: 'late', label: 'Late' }]), { value: 'all', label: 'All statuses' }, ...REPORT_STATUSES.map((s) => ({ value: s }))]} />
          <Select aria-label="Filter by type" value={f.kind} onChange={(v) => setF({ ...f, kind: v })} style={{ width: 180 }} options={[{ value: 'all', label: 'All report types' }, ...Object.entries(REPORT_KINDS).map(([value, label]) => ({ value, label }))]} />
          {zones.length > 1 && <Select aria-label="Filter by zone" value={f.zone} onChange={(v) => setF({ ...f, zone: v })} style={{ width: 130 }} options={[{ value: 'all', label: 'All zones' }, ...zones.map((z) => ({ value: z.id, label: z.name }))]} />}
        </div>
        <Table rowKey="id" size="middle" columns={columns} dataSource={rows} pagination={{ pageSize: 10, showSizeChanger: false }} scroll={{ x: 800 }}
          onRow={(x) => ({ onClick: () => setSel(x.id), className: 'clickable-row' })} locale={{ emptyText: 'No reports match these filters' }} />
      </Card>

      <Drawer open={!!r} onClose={() => setSel(null)} size={500} title={r ? `${r.id} · ${REPORT_KINDS[r.kind]}` : ''} destroyOnHidden>
        {r && (
          <>
            {r.plate && <div style={{ textAlign: 'center', marginBottom: 16 }}><PlateBadge plate={r.plate} size={0.8} /></div>}
            <Descriptions column={1} size="small" bordered styles={{ label: { width: 130 } }}>
              <Descriptions.Item label="Status"><ReportStatusTag status={r.status} /></Descriptions.Item>
              <Descriptions.Item label="Received">{fmtDateTime(r.ts)}</Descriptions.Item>
              {isOpen(r) && r.dueAt != null && <Descriptions.Item label="Answer by">{fmtDateTime(r.dueAt)} ({left(r.dueAt, now)})</Descriptions.Item>}
              <Descriptions.Item label="Zone / place">{zoneName(r.zoneId)} · {r.location}</Descriptions.Item>
              {r.category ? <Descriptions.Item label="Category">{r.category} {r.voice && <Tag icon={<AudioOutlined />} color="blue" style={{ marginLeft: 6 }}>Voice narration</Tag>}</Descriptions.Item> : null}
              {r.reportType ? <Descriptions.Item label="Claim">Plate reported {r.reportType.toLowerCase()}</Descriptions.Item> : null}
              <Descriptions.Item label="Description">{r.description}</Descriptions.Item>
              <Descriptions.Item label="Citizen">{priv.name(r.citizen.name)}</Descriptions.Item>
              {/* the API never sends a citizen's CNIC or phone to the dashboard (privacy); demo data has them */}
              {r.citizen.cnic ? <Descriptions.Item label="CNIC">{priv.cnic(r.citizen.cnic)}</Descriptions.Item> : null}
              {r.citizen.phone ? <Descriptions.Item label="Phone">{priv.phone(r.citizen.phone)}</Descriptions.Item> : null}
              <Descriptions.Item label="Attachments">{r.evidence.length ? r.evidence.map((e, i) => {
                const url = r.media?.[i]?.url;
                const tag = <Tag key={`${e}-${i}`} icon={<PaperClipOutlined />} style={url ? { cursor: 'pointer' } : undefined}>{e}</Tag>;
                return url ? <a key={`${e}-${i}`} href={mediaUrl(url)} target="_blank" rel="noreferrer">{tag}</a> : tag;
              }) : 'None'}</Descriptions.Item>
              {r.reviewNote ? <Descriptions.Item label="Review note">{r.reviewNote}</Descriptions.Item> : null}
              {r.caseId ? <Descriptions.Item label="Linked case"><a onClick={() => nav(`${base}/cases/${r.caseId}`)}>{r.caseId}</a></Descriptions.Item> : null}
            </Descriptions>

            {r.kind === 'lost_stolen' && (
              <Alert style={{ marginTop: 16 }} type={xref?.watch ? 'warning' : 'info'} showIcon
                title={!xref?.watch ? 'Plate is not on the watchlist' : xref.watch.status === 'Pending' ? `${r.plate} is waiting for your ownership check` : `${r.plate} is on the watchlist`}
                description="The plate goes on the watchlist only after you check the proof of ownership and press Verify & resolve. Rejecting the claim removes it." />
            )}

            {xref && (
              <div style={{ marginTop: 20 }}>
                <div className="card-title" style={{ fontSize: 14, marginBottom: 8 }}>Cross-reference with surveillance</div>
                <div className="card-sub" style={{ marginBottom: 8 }}>{xref.seen.length} sighting{xref.seen.length === 1 ? '' : 's'} of {r.plate} in this zone · {xref.alerts.length} related alert{xref.alerts.length === 1 ? '' : 's'}</div>
                {xref.seen[0] && <div className="pill-row" style={{ gridTemplateColumns: '1.3fr 1fr', padding: '10px 14px' }}><span>Last seen {xref.seen[0].cameraId} · {timeAgo(xref.seen[0].ts)}</span><VehicleChip color={xref.seen[0].color} type={xref.seen[0].type} name={xref.seen[0].name} /></div>}
              </div>
            )}

            {!USE_MOCK_DATA && can(user, 'vehicles.search') && <CameraEvidence key={r.uuid} report={r} />}

            <Space style={{ marginTop: 22 }} wrap>
              {r.status === 'New' && <Button type="primary" loading={busy === 'review'} onClick={() => run(() => reportService.setStatus(r.id, 'Under Review'), { success: 'Review started', key: 'review' })}>Start review</Button>}
              {['New', 'Under Review'].includes(r.status) && <Button onClick={() => setCreating(true)}>Create case</Button>}
              {['New', 'Under Review'].includes(r.status) && <Button onClick={() => { setPrompt('resolve'); setText(''); setToCitizen(''); }}>{r.kind === 'lost_stolen' ? 'Verify & resolve' : 'Resolve'}</Button>}
              {['New', 'Under Review'].includes(r.status) && <Button danger onClick={() => { setPrompt('reject'); setText(''); setToCitizen(''); }}>Reject</Button>}
            </Space>
          </>
        )}
      </Drawer>

      <Modal open={!!prompt} onCancel={() => setPrompt(null)} onOk={doPrompt} confirmLoading={busy === 'prompt'} okText={prompt === 'resolve' ? 'Resolve' : 'Reject'} okButtonProps={{ danger: prompt === 'reject' }} title={prompt === 'resolve' ? 'Resolve report' : 'Reject report'} destroyOnHidden>
        <Input.TextArea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="Note for staff" placeholder={prompt === 'resolve' ? 'What was done? (staff only)' : 'Why is this report being rejected? (staff only)'} />
        <Input.TextArea rows={3} maxLength={1000} style={{ marginTop: 12 }} value={toCitizen} onChange={(e) => setToCitizen(e.target.value)} aria-label="Message to the citizen" placeholder="Message to the citizen (optional). They see this in their report's timeline." />
      </Modal>

      <CaseFormModal open={creating} onClose={() => setCreating(false)}
        prefill={r ? { title: `${REPORT_KINDS[r.kind]}${r.plate ? `: ${r.plate}` : ''}`, type: r.kind === 'lost_stolen' ? 'Stolen vehicle' : r.kind === 'complaint' ? 'Traffic violation' : 'Citizen report', zoneId: r.zoneId, linkedReportIds: [r.id], description: r.description, priority: r.kind === 'lost_stolen' ? 'High' : 'Medium', source: `From citizen report ${r.id}` } : {}}
        onCreated={(id) => nav(`${base}/cases/${id}`)} />
    </div>
  );
};

export default Reports;
