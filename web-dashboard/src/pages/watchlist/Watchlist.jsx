import { useMemo, useState } from 'react';
import { Table, Button, Input, Select, Modal, Form, DatePicker, Popconfirm, Space } from 'antd';
import { PlusOutlined, SearchOutlined, EditOutlined, DeleteOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import { Card, PageTop, Pill, StatusStrip } from '../../components/ui/Card';
import useDataStore from '../../store/dataStore';
import { useNow, useUserName, useAction } from '../../hooks/useData';
import { watchlistService } from '../../services/dataService';
import { WATCH_REASONS } from '../../data/constants';
import { fmtDate, normalizePlate, isValidPlate, timeAgo } from '../../utils/format';

const STATUS = { Active: 'success', Expired: 'warning', Removed: 'neutral' };
const REASON = { Stolen: 'danger', Wanted: 'warning', Suspect: 'primary' };

const Watchlist = () => {
  const watchlist = useDataStore((s) => s.watchlist);
  const users = useDataStore((s) => s.users);
  const detections = useDataStore((s) => s.detections);
  const [run, busy] = useAction();
  const nameOf = useUserName();
  const now = useNow(10000);
  const [f, setF] = useState({ q: '', status: 'Active', reason: 'all' });
  const [edit, setEdit] = useState(null); // null | 'new' | entry
  const [form] = Form.useForm();
  const officers = users.filter((u) => u.role === 'officer' && u.active);

  const rows = useMemo(() => watchlist.filter((w) =>
    (f.status === 'all' || w.status === f.status) && (f.reason === 'all' || w.reason === f.reason) && (!f.q || w.plate.includes(f.q.toUpperCase().trim()) || (w.notes || '').toLowerCase().includes(f.q.toLowerCase().trim()))
  ), [watchlist, f]);

  const open = (entry) => setEdit(entry);
  const initial = edit && edit !== 'new'
    ? { plate: edit.plate, reason: edit.reason, notes: edit.notes, officerId: edit.officerId, expiresAt: edit.expiresAt ? dayjs(edit.expiresAt) : null }
    : { reason: 'Suspect' };

  const save = async (v) => {
    const expiresAt = v.expiresAt ? v.expiresAt.endOf('day').valueOf() : null;
    if (edit === 'new') {
      const res = await run(() => watchlistService.add({ ...v, expiresAt }), { success: `${normalizePlate(v.plate)} added to the watchlist`, key: 'save', quiet: true });
      if (!res.ok) { form.setFields([{ name: 'plate', errors: [res.error.message] }]); return; }
    } else {
      const res = await run(() => watchlistService.update(edit.id, { reason: v.reason, notes: v.notes, officerId: v.officerId || null, expiresAt }), { success: 'Entry updated', key: 'save' });
      if (!res.ok) return;
    }
    setEdit(null);
  };

  const columns = [
    { title: 'Plate', dataIndex: 'plate', render: (v, w) => <div><span className="plate-text">{v}</span><div className="card-sub" style={{ fontSize: 11 }}>{w.id}{w.source === 'report' ? ' · from citizen report' : ''}</div></div> },
    { title: 'Reason', dataIndex: 'reason', width: 100, render: (v) => <Pill tone={REASON[v]}>{v}</Pill> },
    { title: 'Notes', dataIndex: 'notes', render: (v) => <span style={{ color: 'var(--text-2)', fontSize: 12.5, display: 'block', maxWidth: 300 }}>{v || '-'}</span> },
    { title: 'Responsible officer', dataIndex: 'officerId', width: 150, render: (v) => (v ? nameOf(v) : <span className="card-sub">Not assigned</span>) },
    { title: 'Last seen', width: 110, render: (_, w) => { const d = detections.find((x) => x.plate === w.plate); return d ? <span style={{ fontSize: 12.5 }}>{d.cameraId}<div className="card-sub" style={{ fontSize: 11 }}>{timeAgo(d.ts)}</div></span> : <span className="card-sub">-</span>; } },
    { title: 'Expires', dataIndex: 'expiresAt', width: 110, render: (v) => (v ? <span style={{ color: v < now ? 'var(--warning)' : 'var(--text-2)', fontSize: 12.5 }}>{fmtDate(v)}</span> : <span className="card-sub">Never</span>) },
    { title: 'Status', dataIndex: 'status', width: 100, render: (v) => <Pill tone={STATUS[v]} dot>{v}</Pill> },
    { title: '', width: 90, render: (_, w) => w.status === 'Active' && (
      <Space size={4}>
        <Button size="small" icon={<EditOutlined />} onClick={() => open(w)} aria-label="Edit entry" />
        <Popconfirm title={`Remove ${w.plate}?`} description="The plate will stop raising alerts." onConfirm={() => run(() => watchlistService.remove(w.id), { success: 'Removed from the watchlist' })}><Button size="small" danger icon={<DeleteOutlined />} aria-label="Remove entry" /></Popconfirm>
      </Space>) },
  ];

  return (
    <div>
      <PageTop title="Watchlist" sub="Plates of investigative interest. A detection of any active plate raises an immediate high-severity alert. Plates reported lost or stolen by citizens join it once staff have checked the proof of ownership."
        right={<Button type="primary" icon={<PlusOutlined />} onClick={() => open('new')}>Add plate</Button>} />
      <StatusStrip active={f.status} onSelect={(st) => setF({ ...f, status: f.status === st ? 'all' : st })}
        items={[['Active', 'var(--success)'], ['Expired', 'var(--warning)'], ['Removed', 'var(--subtle)']].map(([st, color]) => ({ key: st, label: st, color, value: watchlist.filter((w) => w.status === st).length }))} />
      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search plate or notes" style={{ width: 230 }} value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <Select aria-label="Filter by status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 140 }} options={[{ value: 'all', label: 'All statuses' }, ...Object.keys(STATUS).map((s) => ({ value: s }))]} />
          <Select aria-label="Filter by reason" value={f.reason} onChange={(v) => setF({ ...f, reason: v })} style={{ width: 140 }} options={[{ value: 'all', label: 'All reasons' }, ...WATCH_REASONS.map((s) => ({ value: s }))]} />
        </div>
        <Table rowKey="id" size="middle" columns={columns} dataSource={rows} pagination={{ pageSize: 10, showSizeChanger: false }} scroll={{ x: 900 }} locale={{ emptyText: 'No watchlist entries match' }} />
      </Card>

      <Modal open={!!edit} onCancel={() => setEdit(null)} onOk={() => form.submit()} confirmLoading={busy === 'save'} destroyOnHidden okText={edit === 'new' ? 'Add to watchlist' : 'Save changes'} title={edit === 'new' ? 'Add plate to watchlist' : `Edit ${edit?.plate}`}>
        <Form form={form} layout="vertical" initialValues={initial} onFinish={save} requiredMark={false} style={{ marginTop: 14 }}>
          <Form.Item name="plate" label="Number plate" rules={[{ required: true, message: 'Plate is required' }, { validator: (_, v) => (!v || isValidPlate(v) ? Promise.resolve() : Promise.reject(new Error('Use a Pakistani format such as LHR-1234 or LEA-21-1234'))) }]}>
            <Input placeholder="LHR-1234" disabled={edit !== 'new'} style={{ textTransform: 'uppercase' }} />
          </Form.Item>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', columnGap: 14 }}>
            <Form.Item name="reason" label="Reason" rules={[{ required: true }]}><Select options={WATCH_REASONS.map((s) => ({ value: s }))} /></Form.Item>
            <Form.Item name="expiresAt" label="Expiry date (optional)"><DatePicker style={{ width: '100%' }} disabledDate={(d) => d && d < dayjs().startOf('day')} /></Form.Item>
          </div>
          <Form.Item name="officerId" label="Responsible officer (optional)"><Select allowClear placeholder="Notify an officer on every sighting" options={officers.map((o) => ({ value: o.id, label: o.name }))} /></Form.Item>
          <Form.Item name="notes" label="Notes"><Input.TextArea rows={3} placeholder="Why is this plate of interest?" /></Form.Item>
        </Form>
      </Modal>
    </div>
  );
};

export default Watchlist;
