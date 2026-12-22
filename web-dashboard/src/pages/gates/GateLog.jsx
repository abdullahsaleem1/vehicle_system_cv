import { useEffect, useState } from 'react';
import { Row, Col, Tabs, Table, Button, Input, Select, Modal, Form, Radio, Image } from 'antd';
import { PlusOutlined, SearchOutlined, CarOutlined, HomeOutlined, IdcardOutlined, QuestionCircleOutlined } from '@ant-design/icons';
import { Card, PageTop, Pill, StatCard } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import useAuthStore from '../../store/authStore';
import useRemote from '../../hooks/useRemote';
import { useAction, useNow } from '../../hooks/useData';
import { useRealtime } from '../../services/realtime';
import { gateService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { can } from '../../utils/access';
import { DIRECTION, KindPill, LoadError, VISIT_STATUS, at, plateRules, stay } from './parts';

const SIZE = 25;

// Entries and exits at every gate this person may see, and who is inside the society now.
const GateLog = () => {
  const user = useAuthStore((s) => s.user);
  const lastPassage = useRealtime((s) => s.lastPassage);
  const [tab, setTab] = useState('events');
  const [plate, setPlate] = useState('');
  const [gate, setGate] = useState('all');
  const [status, setStatus] = useState('inside');
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [form] = Form.useForm();
  const [run, busy] = useAction();
  useNow(30000);

  const gates = useRemote(gateService.gates);
  const summary = useRemote(gateService.inside);
  const events = useRemote(() => gateService.events({ plate: plate || undefined, gate_id: gate === 'all' ? undefined : gate, page, page_size: SIZE }), [plate, gate, page]);
  const visits = useRemote(() => gateService.visits({ plate: plate || undefined, status: status === 'all' ? undefined : status, page, page_size: SIZE }), [plate, status, page]);
  const { reload: reloadEvents } = events;
  const { reload: reloadVisits } = visits;
  const { reload: reloadSummary } = summary;
  const refresh = () => { reloadEvents(); reloadVisits(); reloadSummary(); };

  // a car has just passed a gate: load the log again (at most once every two seconds)
  useEffect(() => {
    if (!lastPassage) return undefined;
    const t = setTimeout(() => { reloadEvents(); reloadVisits(); reloadSummary(); }, 2000);
    return () => clearTimeout(t);
  }, [lastPassage, reloadEvents, reloadVisits, reloadSummary]);

  const open = (gates.data || []).filter((g) => g.active);
  const add = async (v) => {
    const r = await run(() => gateService.addPassage(v.gate, { plate: v.plate, direction: v.direction, note: v.note || null }), { success: 'Added to the gate log', key: 'add' });
    if (r.ok) { setAdding(false); refresh(); }
  };
  const paging = (d) => ({ current: page, pageSize: SIZE, total: d?.total || 0, onChange: setPage, showSizeChanger: false, hideOnSinglePage: true });
  const visitor = (r) => (r.visitor_name ? <div>{r.visitor_name}<div className="card-sub" style={{ fontSize: 11.5 }}>{r.unit}</div></div> : <span className="card-sub">–</span>);

  const eventCols = [
    { title: 'Time', dataIndex: 'occurred_at', width: 130, render: at },
    { title: 'Plate', dataIndex: 'plate_display', width: 130, render: (v) => <PlateBadge plate={v} size={0.42} /> },
    { title: '', dataIndex: 'direction', width: 80, render: (v) => <Pill tone={DIRECTION[v][1]}>{DIRECTION[v][0]}</Pill> },
    { title: 'Gate', dataIndex: 'gate_name', width: 140 },
    { title: 'Who', dataIndex: 'kind', width: 170, render: (v, e) => <KindPill kind={v} problem={e.pass_problem} /> },
    { title: 'Visitor', width: 150, render: (_, e) => visitor(e) },
    { title: 'Vehicle', width: 130, render: (_, e) => (e.manual ? <span className="card-sub">Added by hand{e.note ? `: ${e.note}` : ''}</span> : `${e.color || ''} ${e.vehicle_type || ''}`.trim() || '–') },
    { title: 'Photo', dataIndex: 'snapshot_url', width: 90, render: (v, e) => (v ? <Image src={mediaUrl(v)} alt={`${e.plate_display} at ${e.gate_name}`} width={64} height={40} style={{ objectFit: 'cover', borderRadius: 6 }} /> : <span className="card-sub">–</span>) },
  ];
  const visitCols = [
    { title: 'Plate', dataIndex: 'plate_display', width: 130, render: (v) => <PlateBadge plate={v} size={0.42} /> },
    { title: 'Who', dataIndex: 'kind', width: 170, render: (v) => <KindPill kind={v} /> },
    { title: 'Visitor', width: 150, render: (_, v) => visitor(v) },
    { title: 'In', width: 170, render: (_, v) => (v.entry_at ? <div>{at(v.entry_at)}<div className="card-sub" style={{ fontSize: 11.5 }}>{v.entry_gate}</div></div> : '–') },
    { title: 'Out', width: 170, render: (_, v) => (v.exit_at ? <div>{at(v.exit_at)}<div className="card-sub" style={{ fontSize: 11.5 }}>{v.exit_gate}</div></div> : '–') },
    { title: 'Stay', width: 110, render: (_, v) => (v.status === 'inside' || v.status === 'left' ? stay(v.entry_at, v.exit_at) : '–') },
    { title: 'Status', dataIndex: 'status', width: 170, render: (v, r) => (
      <span style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap' }}>
        <Pill tone={VISIT_STATUS[v][1]} dot>{VISIT_STATUS[v][0]}</Pill>
        {v === 'inside' && r.pass_until && Date.parse(r.pass_until) < Date.now() && <Pill tone="danger">Pass ended</Pill>}
      </span>) },
  ];
  const n = summary.data || {};

  return (
    <div>
      <PageTop title="Gate Log" sub="Every entry and exit, read by the gate cameras or added by a guard. A car that enters at one gate and leaves at another is one visit."
        right={can(user, 'gatelog.record') && <Button type="primary" icon={<PlusOutlined />} disabled={!open.length} onClick={() => setAdding(true)}>Add by hand</Button>} />
      <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
        <Col xs={12} lg={6}><StatCard title="Inside Now" value={n.inside ?? 0} icon={<CarOutlined />} hint="across all gates" /></Col>
        <Col xs={12} lg={6}><StatCard title="Residents" value={n.resident ?? 0} icon={<HomeOutlined />} tone="success" hint="inside now" /></Col>
        <Col xs={12} lg={6}><StatCard title="Visitors With a Pass" value={n.visitor ?? 0} icon={<IdcardOutlined />} tone="purple" hint="inside now" /></Col>
        <Col xs={12} lg={6}><StatCard title="Without a Pass" value={n.unknown ?? 0} icon={<QuestionCircleOutlined />} tone="warning" hint="inside now" /></Col>
      </Row>
      <Card>
        <LoadError error={gates.error || events.error || visits.error} reload={() => { gates.reload(); refresh(); }} />
        <Tabs activeKey={tab} onChange={(k) => { setTab(k); setPage(1); }} items={[{ key: 'events', label: 'Entries and exits' }, { key: 'visits', label: 'Visits' }]} />
        <div className="toolbar">
          <Input.Search allowClear prefix={<SearchOutlined />} placeholder="Search plate" style={{ width: 220 }} onSearch={(v) => { setPlate(v.trim()); setPage(1); }} />
          {tab === 'events' ? <Select value={gate} onChange={(v) => { setGate(v); setPage(1); }} style={{ width: 180 }} aria-label="Gate" options={[{ value: 'all', label: 'All my gates' }, ...(gates.data || []).map((g) => ({ value: g.id, label: g.name }))]} />
            : <Select value={status} onChange={(v) => { setStatus(v); setPage(1); }} style={{ width: 180 }} aria-label="Status" options={[{ value: 'all', label: 'All visits' }, ...Object.entries(VISIT_STATUS).map(([value, [label]]) => ({ value, label }))]} />}
        </div>
        {tab === 'events'
          ? <Table rowKey="id" size="middle" loading={events.loading} columns={eventCols} dataSource={events.data?.items || []} pagination={paging(events.data)} scroll={{ x: 1000 }} />
          : <Table rowKey="id" size="middle" loading={visits.loading} columns={visitCols} dataSource={visits.data?.items || []} pagination={paging(visits.data)} scroll={{ x: 1000 }} />}
      </Card>

      <Modal open={adding} onCancel={() => setAdding(false)} onOk={() => form.submit()} title="Add an entry or exit" okText="Add" confirmLoading={busy === 'add'} destroyOnHidden>
        <Form form={form} layout="vertical" requiredMark={false} onFinish={add} style={{ marginTop: 14 }} initialValues={{ direction: 'entry', gate: open.length === 1 ? open[0].id : undefined }}>
          <Form.Item name="direction" label="What happened"><Radio.Group optionType="button" buttonStyle="solid" options={[{ value: 'entry', label: 'Entered' }, { value: 'exit', label: 'Left' }]} /></Form.Item>
          <Form.Item name="gate" label="Gate" rules={[{ required: true, message: 'Choose the gate' }]}><Select placeholder="Select gate" options={open.map((g) => ({ value: g.id, label: g.name }))} /></Form.Item>
          <Form.Item name="plate" label="Number plate" rules={plateRules}><Input placeholder="LEA-1234" autoComplete="off" /></Form.Item>
          <Form.Item name="note" label="Note (optional)"><Input maxLength={300} placeholder="Why it was added by hand, e.g. plate covered in mud" /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default GateLog;
