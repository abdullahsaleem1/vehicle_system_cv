import { useState } from 'react';
import { Table, Button, Modal, Form, Input, Select, Checkbox, Switch, Space, Popconfirm, Typography, Alert, Drawer, Tooltip } from 'antd';
import { PlusOutlined, SendOutlined, DeleteOutlined, EditOutlined, HistoryOutlined } from '@ant-design/icons';
import { Card, PageTop, Pill } from '../../components/ui/Card';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { gateService, webhookService } from '../../services/dataService';
import { LoadError, at } from '../gates/parts';

const RESULT = { sent: ['Delivered', 'success'], failed: ['Failed', 'danger'], pending: ['Waiting', 'warning'] };

const Deliveries = ({ hook }) => {
  const { data, error, loading, reload } = useRemote(() => webhookService.deliveries(hook.id), [hook.id]);
  return (
    <>
      <Button size="small" style={{ marginBottom: 12 }} onClick={reload}>Refresh</Button>
      <LoadError error={error} reload={reload} />
      <Table rowKey="id" size="small" loading={loading} dataSource={data || []} pagination={false} locale={{ emptyText: 'Nothing sent in the last 7 days' }}
        columns={[
          { title: 'Time', dataIndex: 'created_at', render: at }, { title: 'Event', dataIndex: 'event' },
          { title: 'Result', dataIndex: 'status', render: (s, m) => <><Pill tone={RESULT[s][1]}>{RESULT[s][0]}</Pill>{m.last_error && <div className="card-sub">{m.last_error}</div>}</> },
          { title: 'Tries', dataIndex: 'attempts', width: 60 },
        ]} />
    </>
  );
};

// Events for other systems, such as the traffic authority's portal in the report's deployment diagram (FR-15).
const Webhooks = () => {
  const { data, error, loading, reload } = useRemote(async () => {
    const [hooks, events, societies] = await Promise.all([webhookService.list(), webhookService.events(), gateService.societies()]);
    return { hooks, events, societies };
  });
  const [run, busy] = useAction();
  const [editing, setEditing] = useState(null);             // {} for a new one
  const [secret, setSecret] = useState(null);
  const [history, setHistory] = useState(null);
  const [form] = Form.useForm();
  const places = data?.societies || [];
  const save = async () => {
    const v = await form.validateFields();
    const body = { ...v, society_id: v.society_id || null };
    const r = await run(() => (editing.id ? webhookService.update(editing.id, body) : webhookService.create(body)), { success: 'Webhook saved', key: 'save' });
    if (!r.ok) return;
    setEditing(null);
    if (r.data.secret) setSecret(r.data.secret);
    reload();
  };
  const act = async (fn, opts) => { await run(fn, opts); reload(); };
  const columns = [
    { title: 'Name', dataIndex: 'name', render: (v, h) => <><b style={{ color: 'var(--text)' }}>{v}</b><div className="card-sub" style={{ overflowWrap: 'anywhere' }}>{h.url}</div></> },
    { title: 'Events', dataIndex: 'events', render: (v) => v.map((e) => <div key={e} style={{ fontSize: 12.5 }}>{data.events[e] || e}</div>) },
    { title: 'Covers', dataIndex: 'society_id', render: (v) => places.find((s) => s.id === v)?.name || 'Everywhere' },
    { title: 'Last 7 days', render: (_, h) => <span style={{ fontSize: 12.5 }}>{h.sent} delivered{h.waiting > 0 && `, ${h.waiting} waiting`}{h.failed > 0 && <span style={{ color: 'var(--danger)' }}>, {h.failed} failed</span>}</span> },
    { title: 'On', dataIndex: 'active', width: 70, render: (v, h) => <Switch size="small" checked={v} aria-label={`${h.name} on or off`} onChange={(active) => act(() => webhookService.update(h.id, { active }))} /> },
    { title: 'Actions', width: 170, render: (_, h) => (
      <Space size={4}>
        <Tooltip title="Send a test message"><Button size="small" aria-label="Send a test message" icon={<SendOutlined />} disabled={!h.active} onClick={() => act(() => webhookService.test(h.id), { success: 'Test queued. See the result under history.' })} /></Tooltip>
        <Tooltip title="History"><Button size="small" aria-label="History" icon={<HistoryOutlined />} onClick={() => setHistory(h)} /></Tooltip>
        <Tooltip title="Edit"><Button size="small" aria-label="Edit" icon={<EditOutlined />} onClick={() => setEditing(h)} /></Tooltip>
        <Popconfirm title={`Delete ${h.name}?`} onConfirm={() => act(() => webhookService.remove(h.id), { success: 'Webhook deleted' })}><Tooltip title="Delete"><Button size="small" danger aria-label="Delete" icon={<DeleteOutlined />} /></Tooltip></Popconfirm>
      </Space>) },
  ];
  return (
    <div>
      <PageTop title="Webhooks" sub="Send events to another system as they happen. Each message is signed, and is tried again for several hours if the other side is down."
        right={<Button type="primary" icon={<PlusOutlined />} disabled={!data} onClick={() => setEditing({})}>Add webhook</Button>} />
      <Card>
        <LoadError error={error} reload={reload} />
        <Table rowKey="id" size="middle" loading={loading} columns={columns} dataSource={data?.hooks || []} pagination={false} scroll={{ x: 860 }} locale={{ emptyText: 'No other system receives events yet' }} />
      </Card>
      <Modal open={!!editing} title={editing?.id ? 'Edit webhook' : 'Add webhook'} okText="Save" confirmLoading={busy === 'save'} onOk={save} onCancel={() => setEditing(null)} destroyOnHidden>
        {editing && (
          <Form form={form} layout="vertical" preserve={false} initialValues={{ name: editing.name, url: editing.url, events: editing.events || [], society_id: editing.society_id || '' }}>
            <Form.Item name="name" label="Name" rules={[{ required: true, min: 2, message: 'Give it a name' }]}><Input placeholder="Traffic authority portal" /></Form.Item>
            <Form.Item name="url" label="Address" rules={[{ required: true, type: 'url', message: 'Enter a full https:// address' }]}><Input placeholder="https://portal.example.com/ivvsp" /></Form.Item>
            <Form.Item name="society_id" label="Covers"><Select options={[{ value: '', label: 'Everywhere' }, ...places.map((s) => ({ value: s.id, label: s.name }))]} /></Form.Item>
            <Form.Item name="events" label="Events" rules={[{ required: true, message: 'Choose at least one' }]}>
              <Checkbox.Group style={{ display: 'grid', gap: 6 }} options={Object.entries(data.events).map(([value, label]) => ({ value, label }))} />
            </Form.Item>
            <p className="card-sub">Messages contain plates, places and what a citizen wrote, but not citizens&apos; names or contact details. Add only systems you trust.</p>
          </Form>
        )}
      </Modal>
      <Modal open={!!secret} title="Copy the signing secret now" footer={<Button type="primary" onClick={() => setSecret(null)}>I have copied it</Button>} closable={false}>
        <Alert type="warning" showIcon title="It is shown only once" description="The receiving system uses it to check that a message really came from here." style={{ marginBottom: 12 }} />
        <Typography.Text code copyable style={{ overflowWrap: 'anywhere' }}>{secret}</Typography.Text>
      </Modal>
      <Drawer open={!!history} onClose={() => { setHistory(null); reload(); }} size={560} title={history?.name} destroyOnHidden>{history && <Deliveries hook={history} />}</Drawer>
    </div>
  );
};
export default Webhooks;
