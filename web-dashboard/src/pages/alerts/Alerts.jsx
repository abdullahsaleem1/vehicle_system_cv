import { useMemo, useState } from 'react';
import { Table, Input, Select, Button, Drawer, Descriptions, Timeline, Modal, Radio, Space, Popconfirm, Tooltip } from 'antd';
import { SearchOutlined, CheckOutlined, ArrowUpOutlined, CloseOutlined, LinkOutlined, PlusOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { Card, PageTop, StatusStrip } from '../../components/ui/Card';
import { SeverityTag, AlertStatusTag, VehicleChip } from '../../components/ui/Tags';
import PlateBadge from '../../components/charts/PlateBadge';
import CaseFormModal from '../../components/common/CaseFormModal';
import { useScoped, useLookups, useNow, useAction } from '../../hooks/useData';
import { alertService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { codeOf } from '../../services/backend';
import { ALERT_TYPES, ROLE_BASE, ALERT_STATUS_STYLE } from '../../data/constants';
import { fmtDateTime, timeAgo } from '../../utils/format';

const OWNER_ANSWER = { waiting: 'No answer yet. They were asked in the app.', mine: 'It is me', stolen: 'It is stolen' };
const DISMISS = ['False positive', 'Duplicate alert', 'Verified, no action needed', 'Other'];

const Alerts = () => {
  const nav = useNavigate();
  const { alerts, cases, zones, user } = useScoped();
  const [run, busy] = useAction();
  const { zoneName } = useLookups();
  useNow(5000);
  const [f, setF] = useState({ q: '', severity: 'all', status: 'open', type: 'all', zone: 'all' });
  const [sel, setSel] = useState(null);
  const [dismissFor, setDismissFor] = useState(null);
  const [reason, setReason] = useState(DISMISS[0]);
  const [linkFor, setLinkFor] = useState(null);
  const [linkCase, setLinkCase] = useState(null);
  const [newCaseFor, setNewCaseFor] = useState(null);
  const base = ROLE_BASE[user.role];

  const rows = useMemo(() => alerts.filter((a) =>
    (f.status === 'all' || (f.status === 'open' ? a.status !== 'Closed' : a.status === f.status))
    && (f.severity === 'all' || a.severity === f.severity) && (f.type === 'all' || a.type === f.type) && (f.zone === 'all' || a.zoneId === f.zone)
    && (!f.q || a.plate.includes(f.q.toUpperCase().trim()) || a.id.toLowerCase().includes(f.q.toLowerCase().trim()))
  ), [alerts, f]);
  const count = (s) => alerts.filter((a) => a.status === s).length;
  const live = sel ? alerts.find((a) => a.id === sel) : null;
  // an alert can load before its case, whose number is only known once the cases are here
  const caseName = (id) => { const code = codeOf(id); return code.length < 30 ? code : 'Open the case'; };
  const openCases = cases.filter((c) => c.status !== 'Closed');

  const doAck = (a) => run(() => alertService.acknowledge(a.id), { success: `${a.id} acknowledged`, key: `ack-${a.id}` });
  const doEsc = (a) => run(() => alertService.escalate(a.id), { success: `${a.id} escalated to senior administrators`, key: `esc-${a.id}` });

  const actions = (a) => (a.status === 'Closed' ? null : (
    <Space size={4} onClick={(e) => e.stopPropagation()}>
      {a.status !== 'Acknowledged' && <Tooltip title="Acknowledge"><Button size="small" type="primary" icon={<CheckOutlined />} loading={busy === `ack-${a.id}`} onClick={() => doAck(a)} aria-label="Acknowledge" /></Tooltip>}
      {a.status !== 'Escalated' && user.role !== 'super_admin' && (
        <Popconfirm title="Escalate this alert?" description="Senior administrators will be notified." onConfirm={() => doEsc(a)}><Tooltip title="Escalate"><Button size="small" icon={<ArrowUpOutlined />} loading={busy === `esc-${a.id}`} aria-label="Escalate" /></Tooltip></Popconfirm>
      )}
      <Tooltip title="Link to case"><Button size="small" icon={<LinkOutlined />} aria-label="Link to case" onClick={() => { setLinkFor(a); setLinkCase(null); }} /></Tooltip>
      <Tooltip title="Dismiss"><Button size="small" danger icon={<CloseOutlined />} aria-label="Dismiss" onClick={() => { setDismissFor(a); setReason(DISMISS[0]); }} /></Tooltip>
    </Space>
  ));

  const columns = [
    { title: 'Severity', dataIndex: 'severity', width: 96, render: (v) => <SeverityTag severity={v} />, sorter: (a, b) => ['low', 'medium', 'high'].indexOf(a.severity) - ['low', 'medium', 'high'].indexOf(b.severity) },
    { title: 'Alert', dataIndex: 'id', width: 100, render: (v) => <span style={{ color: 'var(--muted)', fontSize: 12 }}>{v}</span> },
    { title: 'Plate', dataIndex: 'plate', render: (v, a) => <div><span className="plate-text">{v}</span>{!v && <span className="card-sub">Plate not read</span>}{a.vehicleType && <div className="card-sub" style={{ fontSize: 11 }}><VehicleChip color={a.color} type={a.vehicleType} name={a.vehicleName} /></div>}</div> },
    { title: 'Reason', dataIndex: 'reason', render: (v, a) => <div style={{ maxWidth: 280 }}><div style={{ color: 'var(--text)', fontSize: 13 }}>{v}</div><div className="card-sub" style={{ fontSize: 11 }}>{ALERT_TYPES[a.type]}</div></div> },
    { title: 'Zone', dataIndex: 'zoneId', width: 90, render: (v, a) => <div>{zoneName(v)}<div className="card-sub" style={{ fontSize: 11 }}>{a.cameraId}</div></div> },
    { title: 'Raised', dataIndex: 'ts', width: 100, sorter: (a, b) => a.ts - b.ts, defaultSortOrder: 'descend', render: (v) => <span style={{ color: 'var(--muted)', fontSize: 12.5 }}>{timeAgo(v)}</span> },
    { title: 'Status', dataIndex: 'status', width: 120, render: (v, a) => <div><AlertStatusTag status={v} />{a.caseId && <div className="card-sub" style={{ fontSize: 11, marginTop: 3 }}>{caseName(a.caseId)}</div>}</div> },
    { title: 'Actions', width: 150, render: (_, a) => actions(a) },
  ];

  return (
    <div>
      <PageTop title="Alert Management" sub="Alerts are raised automatically from accidents, dangerous driving, watchlist matches, cloned plates, plates on the wrong vehicle, locked vehicles that move, speed and unusual visits. Unacknowledged alerts escalate after 30 minutes." />

      <StatusStrip active={f.status} onSelect={(st) => setF({ ...f, status: f.status === st ? 'open' : st })}
        items={['New', 'Acknowledged', 'Escalated', 'Closed'].map((st) => ({ key: st, label: st, value: count(st), color: ALERT_STATUS_STYLE[st].solid }))} />

      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search plate or alert ID" style={{ width: 220 }} value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <Select aria-label="Filter by status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 150 }} options={[{ value: 'open', label: 'All open' }, { value: 'all', label: 'All statuses' }, ...['New', 'Acknowledged', 'Escalated', 'Closed'].map((s) => ({ value: s }))]} />
          <Select aria-label="Filter by severity" value={f.severity} onChange={(v) => setF({ ...f, severity: v })} style={{ width: 140 }} options={[{ value: 'all', label: 'All severities' }, { value: 'high', label: 'High' }, { value: 'medium', label: 'Medium' }, { value: 'low', label: 'Low' }]} />
          <Select aria-label="Filter by type" value={f.type} onChange={(v) => setF({ ...f, type: v })} style={{ width: 170 }} options={[{ value: 'all', label: 'All types' }, ...Object.entries(ALERT_TYPES).map(([value, label]) => ({ value, label }))]} />
          {zones.length > 1 && <Select aria-label="Filter by zone" value={f.zone} onChange={(v) => setF({ ...f, zone: v })} style={{ width: 130 }} options={[{ value: 'all', label: 'All zones' }, ...zones.map((z) => ({ value: z.id, label: z.name }))]} />}
        </div>
        <Table rowKey="id" size="middle" columns={columns} dataSource={rows} pagination={{ pageSize: 10, showSizeChanger: false }} scroll={{ x: 900 }}
          onRow={(a) => ({ onClick: () => setSel(a.id), className: 'clickable-row' })} locale={{ emptyText: 'No alerts match these filters' }} />
      </Card>

      <Drawer open={!!live} onClose={() => setSel(null)} size={480} title={live ? `${live.id} · ${ALERT_TYPES[live.type]}` : ''} destroyOnHidden>
        {live && (
          <>
            {live.snapshot && <img src={mediaUrl(live.snapshot)} alt="Picture from the camera" style={{ width: '100%', borderRadius: 8, marginBottom: 14, display: 'block' }} />}
            {live.type === 'accident' && <Button block danger type="primary" style={{ marginBottom: 14 }} onClick={() => nav(`${base}/road-safety?accident=${live.id}`)}>Open the accident</Button>}
            {live.plate && <div style={{ textAlign: 'center', marginBottom: 18 }}><PlateBadge plate={live.plate} size={0.85} /></div>}
            <Descriptions column={1} size="small" bordered styles={{ label: { width: 130 } }}>
              <Descriptions.Item label="Severity"><SeverityTag severity={live.severity} /></Descriptions.Item>
              <Descriptions.Item label="Status"><AlertStatusTag status={live.status} /></Descriptions.Item>
              <Descriptions.Item label="Reason">{live.reason}</Descriptions.Item>
              {live.vehicleType && <Descriptions.Item label="Vehicle"><VehicleChip color={live.color} type={live.vehicleType} name={live.vehicleName} /></Descriptions.Item>}
              <Descriptions.Item label="Location">{[zoneName(live.zoneId), live.cameraName || live.cameraId].filter(Boolean).join(' · ')}</Descriptions.Item>
              {live.details?.registered && <Descriptions.Item label="Plate's record">{live.details.registered.color} {live.details.registered.make} {live.details.registered.model} ({live.details.registered.type})<div className="card-sub">Demo registry data</div></Descriptions.Item>}
              {OWNER_ANSWER[live.details?.owner_answer] && <Descriptions.Item label="Owner says">{OWNER_ANSWER[live.details.owner_answer]}</Descriptions.Item>}
              {live.details?.last_seen && <Descriptions.Item label="Before that">{live.details.last_seen}</Descriptions.Item>}
              <Descriptions.Item label="Raised">{fmtDateTime(live.ts)}</Descriptions.Item>
              <Descriptions.Item label="Linked case">{live.caseId ? <a onClick={() => nav(`${base}/cases/${live.caseId}`)}>{caseName(live.caseId)}</a> : 'None'}</Descriptions.Item>
              {live.closedReason && <Descriptions.Item label="Closed because">{live.closedReason}</Descriptions.Item>}
            </Descriptions>
            <div className="card-title" style={{ fontSize: 15, margin: '22px 0 10px' }}>History</div>
            <Timeline items={live.history.map((h) => ({ content: <div style={{ fontSize: 12.5 }}><b>{h.action}</b><div className="card-sub">{h.by} · {fmtDateTime(h.at)}</div></div> }))} />
            {live.status !== 'Closed' && <div style={{ marginTop: 10 }}>{actions(live)}</div>}
          </>
        )}
      </Drawer>

      <Modal open={!!dismissFor} onCancel={() => setDismissFor(null)} title={`Dismiss ${dismissFor?.plate || dismissFor?.id}`} okText="Dismiss alert" okButtonProps={{ danger: true }}
        confirmLoading={busy === 'dismiss'} onOk={async () => { const r = await run(() => alertService.dismiss(dismissFor.id, reason), { success: 'Alert dismissed', key: 'dismiss' }); if (r.ok) setDismissFor(null); }}>
        <p className="card-sub" style={{ marginBottom: 12 }}>Choose why this alert is being closed. The reason is stored in the audit log.</p>
        <Radio.Group value={reason} onChange={(e) => setReason(e.target.value)} style={{ display: 'grid', gap: 10 }}>{DISMISS.map((d) => <Radio key={d} value={d}>{d}</Radio>)}</Radio.Group>
      </Modal>

      <Modal open={!!linkFor} onCancel={() => setLinkFor(null)} title={`Link ${linkFor?.plate || linkFor?.id} to a case`} okText="Link to case" okButtonProps={{ disabled: !linkCase }}
        confirmLoading={busy === 'link'} onOk={async () => { const r = await run(() => alertService.linkToCase(linkFor.id, linkCase), { success: `Linked to ${linkCase}`, key: 'link' }); if (r.ok) setLinkFor(null); }}
        footer={(_, { OkBtn, CancelBtn }) => (
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <Button icon={<PlusOutlined />} onClick={() => { setNewCaseFor(linkFor); setLinkFor(null); }}>Create new case</Button>
            <Space><CancelBtn /><OkBtn /></Space>
          </div>
        )}>
        <Select style={{ width: '100%', marginTop: 8 }} placeholder="Select an active case" value={linkCase} onChange={setLinkCase}
          options={openCases.map((c) => ({ value: c.id, label: `${c.id} · ${c.title}` }))} notFoundContent="No active cases in your scope" />
      </Modal>

      <CaseFormModal open={!!newCaseFor} onClose={() => setNewCaseFor(null)}
        prefill={newCaseFor ? { title: `${ALERT_TYPES[newCaseFor.type]}: ${newCaseFor.plate}`, type: newCaseFor.type === 'clone' ? 'Clone plate' : newCaseFor.type === 'stolen' ? 'Stolen vehicle' : 'Suspicious activity', zoneId: newCaseFor.zoneId, linkedAlertIds: [newCaseFor.id], priority: newCaseFor.severity === 'high' ? 'High' : 'Medium', description: `${newCaseFor.reason}. ${newCaseFor.color} ${newCaseFor.vehicleType} detected by ${newCaseFor.cameraId}.`, source: `From alert ${newCaseFor.id}` } : {}}
        onCreated={(id) => nav(`${base}/cases/${id}`)} />
    </div>
  );
};

export default Alerts;
