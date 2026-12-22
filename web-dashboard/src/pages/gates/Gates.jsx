import { useState } from 'react';
import { Table, Button, Modal, Form, Input, InputNumber, Select, Switch } from 'antd';
import { PlusOutlined, EditOutlined, BankOutlined, LoginOutlined } from '@ant-design/icons';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import useAuthStore from '../../store/authStore';
import useDataStore from '../../store/dataStore';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { gateService } from '../../services/dataService';
import { LoadError } from './parts';

const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: h, label: `${String(h).padStart(2, '0')}:00` }));
const night = (s) => (s.night_from_hour === s.night_to_hour ? 'Off' : `${HOURS[s.night_from_hour].label} to ${HOURS[s.night_to_hour].label}`);

const Gates = () => {
  const owner = useAuthStore((s) => s.user.role === 'super_admin');
  const zones = useDataStore((s) => s.zones);
  const cameras = useDataStore((s) => s.cameras);
  const [society, setSociety] = useState(null);  // null | 'new' | society
  const [gate, setGate] = useState(null);        // null | 'new' | gate
  const [sf] = Form.useForm();
  const [gf] = Form.useForm();
  const [run, busy] = useAction();
  const societies = useRemote(gateService.societies);
  const gates = useRemote(gateService.gates);
  const nameOf = (id) => societies.data?.find((s) => s.id === id)?.name || 'No society';
  const usable = zones.filter((z) => z.societyId);

  const saveSociety = async (v) => {
    const r = await run(() => (society === 'new' ? gateService.createSociety(v) : gateService.updateSociety(society.id, v)), { success: 'Society saved', key: 'society' });
    if (r.ok) { setSociety(null); societies.reload(); }
  };
  const saveGate = async (v) => {
    const r = await run(() => (gate === 'new' ? gateService.createGate(v) : gateService.updateGate(gate.id, { name: v.name })), { success: 'Gate saved', key: 'gate' });
    if (r.ok) { setGate(null); gates.reload(); }
  };

  return (
    <div>
      <PageTop title="Societies & Gates" sub="A society has zones, a zone has gates, and a gate has cameras. After adding a gate, open Zones & Devices to say which cameras watch it and whether they see entries, exits or both." />
      <LoadError error={societies.error || gates.error} reload={() => { societies.reload(); gates.reload(); }} />
      <Card style={{ marginBottom: 16, height: 'auto' }}>
        <CardHead icon={<BankOutlined />} title="Societies" right={owner && <Button type="primary" icon={<PlusOutlined />} onClick={() => setSociety('new')}>Add society</Button>} />
        <Table rowKey="id" size="middle" loading={societies.loading} dataSource={societies.data || []} pagination={false} scroll={{ x: 800 }} columns={[
          { title: 'Society', dataIndex: 'name', render: (v, s) => <div><b style={{ color: 'var(--text)' }}>{v}</b><div className="card-sub" style={{ fontSize: 11.5 }}>{s.city}</div></div> },
          { title: 'Zones', width: 80, render: (_, s) => zones.filter((z) => z.societyId === s.id).length },
          { title: 'Gates', width: 80, render: (_, s) => (gates.data || []).filter((g) => g.society_id === s.id).length },
          { title: 'Visitor exit limit', dataIndex: 'visitor_timeout_hours', render: (v) => `${v} hours` },
          { title: 'Resident exit limit', dataIndex: 'resident_timeout_days', render: (v) => `${v} days` },
          { title: 'Night alert, no pass', render: (_, s) => night(s) },
          { title: '', width: 60, render: (_, s) => <Button size="small" icon={<EditOutlined />} onClick={() => setSociety(s)} aria-label={`Edit ${s.name}`} /> },
        ]} />
      </Card>
      <Card style={{ height: 'auto' }}>
        <CardHead icon={<LoginOutlined />} title="Gates" sub={usable.length ? undefined : 'Put a zone in a society first: open Zones & Devices and edit the zone.'}
          right={<Button type="primary" icon={<PlusOutlined />} disabled={!usable.length} onClick={() => setGate('new')}>Add gate</Button>} />
        <Table rowKey="id" size="middle" loading={gates.loading} dataSource={gates.data || []} pagination={false} scroll={{ x: 800 }} columns={[
          { title: 'Gate', dataIndex: 'name', render: (v) => <b style={{ color: 'var(--text)' }}>{v}</b> },
          { title: 'Society', dataIndex: 'society_id', render: nameOf },
          { title: 'Zone', dataIndex: 'zone_name' },
          { title: 'Cameras', render: (_, g) => {
            const seen = cameras.filter((c) => c.gateId === g.id && c.enabled);
            if (!seen.length) return <Pill tone="warning">None yet</Pill>;
            const sees = (d) => seen.some((c) => c.gateDirection === d || c.gateDirection === 'both');
            return <span>{seen.length}{!sees('entry') && <Pill tone="warning" style={{ marginLeft: 8 }}>No entry camera</Pill>}{!sees('exit') && <Pill tone="warning" style={{ marginLeft: 8 }}>No exit camera</Pill>}</span>;
          } },
          { title: 'Open', dataIndex: 'active', width: 80, render: (v, g) => <Switch checked={v} loading={busy === g.id} aria-label={`${g.name} open`} onChange={async (on) => { const r = await run(() => gateService.updateGate(g.id, { active: on }), { key: g.id, success: on ? `${g.name} is open` : `${g.name} is closed. Its cameras no longer add to the log.` }); if (r.ok) gates.reload(); }} /> },
          { title: '', width: 60, render: (_, g) => <Button size="small" icon={<EditOutlined />} onClick={() => setGate(g)} aria-label={`Edit ${g.name}`} /> },
        ]} />
      </Card>

      <Modal open={!!society} onCancel={() => setSociety(null)} onOk={() => sf.submit()} title={society === 'new' ? 'Add society' : `Edit ${society?.name}`} okText="Save" confirmLoading={busy === 'society'} destroyOnHidden>
        <Form form={sf} layout="vertical" requiredMark={false} onFinish={saveSociety} style={{ marginTop: 14 }}
          initialValues={society && society !== 'new' ? society : { visitor_timeout_hours: 24, resident_timeout_days: 30, night_from_hour: 23, night_to_hour: 5 }}>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', columnGap: 14 }}>
            <Form.Item name="name" label="Name" rules={[{ required: true, min: 2, message: 'Enter the name' }]}><Input maxLength={100} /></Form.Item>
            <Form.Item name="city" label="City"><Input maxLength={80} /></Form.Item>
            <Form.Item name="visitor_timeout_hours" label="Visitor exit limit (hours)" extra="After this, a visitor's exit counts as not seen." rules={[{ required: true }]}><InputNumber min={1} max={336} style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="resident_timeout_days" label="Resident exit limit (days)" extra="Residents may stay parked for longer." rules={[{ required: true }]}><InputNumber min={1} max={365} style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="night_from_hour" label="Night alert from" extra="For cars that enter without a pass."><Select options={HOURS} /></Form.Item>
            <Form.Item name="night_to_hour" label="Night alert until" extra="Choose the same hour twice to turn it off."><Select options={HOURS} /></Form.Item>
          </div>
        </Form>
      </Modal>
      <Modal open={!!gate} onCancel={() => setGate(null)} onOk={() => gf.submit()} title={gate === 'new' ? 'Add gate' : `Edit ${gate?.name}`} okText="Save" confirmLoading={busy === 'gate'} destroyOnHidden>
        <Form form={gf} layout="vertical" requiredMark={false} onFinish={saveGate} style={{ marginTop: 14 }} initialValues={gate && gate !== 'new' ? gate : {}}>
          <Form.Item name="name" label="Name" rules={[{ required: true, min: 2, message: 'Enter the name' }]}><Input maxLength={100} placeholder="Gate 1, Main Boulevard" /></Form.Item>
          <Form.Item name="zone_id" label="Zone" rules={[{ required: true, message: 'Choose the zone' }]}><Select disabled={gate !== 'new'} options={usable.map((z) => ({ value: z.id, label: `${z.name} (${nameOf(z.societyId)})` }))} /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default Gates;
