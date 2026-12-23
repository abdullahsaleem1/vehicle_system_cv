import { useState } from 'react';
import { Table, Button, Input, Modal, Form, Select, DatePicker, Popconfirm, Switch } from 'antd';
import { PlusOutlined, SearchOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { Card, PageTop, Pill } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import useAuthStore from '../../store/authStore';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { gateService } from '../../services/dataService';
import { can } from '../../utils/access';
import { LoadError, at, plateRules } from './parts';

const SIZE = 25;
const state = (p) => {
  if (p.status === 'cancelled') return ['Cancelled', 'neutral'];
  if (Date.parse(p.valid_until) < Date.now()) return ['Ended', 'neutral'];
  return Date.parse(p.valid_from) > Date.now() ? ['Upcoming', 'primary'] : ['Valid now', 'success'];
};

const Passes = () => {
  const user = useAuthStore((s) => s.user);
  const [plate, setPlate] = useState('');
  const [current, setCurrent] = useState(true);
  const [page, setPage] = useState(1);
  const [adding, setAdding] = useState(false);
  const [form] = Form.useForm();
  const society = Form.useWatch('society', form);
  const [run, busy] = useAction();
  const societies = useRemote(gateService.societies);
  const gates = useRemote(gateService.gates);
  const passes = useRemote(() => gateService.passes({ plate: plate || undefined, current, page, page_size: SIZE }), [plate, current, page]);
  const manage = can(user, 'passes.manage');
  const guard = !!user.gateIds;      // guards make passes only for their own gates

  const only = societies.data?.length === 1 ? societies.data[0].id : undefined;
  const choices = (gates.data || []).filter((g) => g.active && g.society_id === (society || only));
  const save = async (v) => {
    const r = await run(() => gateService.createPass({
      society_id: v.society || only, plate: v.plate, visitor_name: v.visitor, unit: v.unit, gate_ids: v.gates || [],
      valid_from: v.time[0].toISOString(), valid_until: v.time[1].toISOString(),
    }), { success: 'Pass created', key: 'save' });
    if (r.ok) { setAdding(false); passes.reload(); }
  };

  const columns = [
    { title: 'Plate', dataIndex: 'plate_display', width: 130, render: (v) => <PlateBadge plate={v} size={0.42} /> },
    { title: 'Visitor', dataIndex: 'visitor_name', render: (v, p) => <div><b style={{ color: 'var(--text)' }}>{v}</b><div className="card-sub" style={{ fontSize: 11.5 }}>{p.reference}</div></div> },
    { title: 'Visiting', dataIndex: 'unit' },
    { title: 'Gates', dataIndex: 'gate_names', render: (v) => (v.length ? v.join(', ') : 'Every gate') },
    { title: 'From', dataIndex: 'valid_from', width: 125, render: at },
    { title: 'Until', dataIndex: 'valid_until', width: 125, render: at },
    { title: 'Made by', dataIndex: 'by_resident', width: 100, render: (v) => (v ? 'Resident' : 'Staff') },
    { title: 'Status', width: 110, render: (_, p) => <Pill tone={state(p)[1]} dot>{state(p)[0]}</Pill> },
    ...(manage ? [{ title: '', width: 90, render: (_, p) => (p.status === 'active' && Date.parse(p.valid_until) > Date.now() ? (
      <Popconfirm title="Cancel this pass?" description="The visitor will count as having no pass." okText="Cancel pass" cancelText="Keep"
        onConfirm={async () => { const r = await run(() => gateService.cancelPass(p.id), { success: 'Pass cancelled', key: p.id }); if (r.ok) passes.reload(); }}>
        <Button size="small" danger loading={busy === p.id}>Cancel</Button>
      </Popconfirm>) : null) }] : []),
  ];

  return (
    <div>
      <PageTop title="Visitor Passes" sub="A pass covers one plate for a set time, at every gate or only at chosen gates. If the visitor stays past the end, staff get an alert."
        right={manage && <Button type="primary" icon={<PlusOutlined />} disabled={!societies.data?.length} onClick={() => setAdding(true)}>New pass</Button>} />
      <Card>
        <LoadError error={passes.error || societies.error} reload={() => { societies.reload(); gates.reload(); passes.reload(); }} />
        <div className="toolbar">
          <Input.Search allowClear prefix={<SearchOutlined />} placeholder="Search plate" style={{ width: 220 }} onSearch={(v) => { setPlate(v.trim()); setPage(1); }} />
          <label style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13 }}><Switch size="small" aria-label="Only valid and upcoming" checked={current} onChange={(v) => { setCurrent(v); setPage(1); }} /> Only valid and upcoming</label>
        </div>
        <Table rowKey="id" size="middle" loading={passes.loading} columns={columns} dataSource={passes.data?.items || []} scroll={{ x: 1000 }}
          pagination={{ current: page, pageSize: SIZE, total: passes.data?.total || 0, onChange: setPage, showSizeChanger: false, hideOnSinglePage: true }} />
      </Card>
      <Modal open={adding} onCancel={() => setAdding(false)} onOk={() => form.submit()} title="New visitor pass" okText="Create pass" confirmLoading={busy === 'save'} destroyOnHidden>
        <Form form={form} layout="vertical" requiredMark={false} onFinish={save} style={{ marginTop: 14 }}
          initialValues={{ time: [dayjs(), dayjs().add(4, 'hour')], gates: guard && user.gateIds.length === 1 ? user.gateIds : [] }}>
          {!only && <Form.Item name="society" label="Society" rules={[{ required: true, message: 'Choose the society' }]}><Select onChange={() => form.setFieldValue('gates', [])} options={(societies.data || []).map((s) => ({ value: s.id, label: s.name }))} /></Form.Item>}
          <Form.Item name="plate" label="Number plate" rules={plateRules}><Input placeholder="LEA-1234" autoComplete="off" /></Form.Item>
          <Form.Item name="visitor" label="Visitor's name" rules={[{ required: true, min: 2, message: 'Enter the name' }]}><Input maxLength={100} /></Form.Item>
          <Form.Item name="unit" label="House being visited" rules={[{ required: true, message: 'Enter the house' }]}><Input maxLength={100} placeholder="House 12, Street 4, Sector C" /></Form.Item>
          <Form.Item name="time" label="Valid from and until" rules={[{ required: true, message: 'Choose the times' }]}><DatePicker.RangePicker showTime={{ format: 'HH:mm' }} format="DD MMM YYYY HH:mm" style={{ width: '100%' }} /></Form.Item>
          <Form.Item name="gates" label="Gates" rules={guard ? [{ required: true, message: 'Choose your gate' }] : []}><Select mode="multiple" placeholder={guard ? 'Choose your gate' : 'Every gate'} options={choices.map((g) => ({ value: g.id, label: g.name }))} /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default Passes;
