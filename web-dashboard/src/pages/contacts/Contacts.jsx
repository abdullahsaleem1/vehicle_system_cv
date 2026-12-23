import { useState } from 'react';
import { Table, Button, Modal, Input } from 'antd';
import { Card, PageTop, Pill } from '../../components/ui/Card';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { contactService } from '../../services/dataService';
import { LoadError, at } from '../gates/parts';

const KIND = { demo: ['Demo request', 'primary'], deletion: ['Delete my data', 'warning'] };

// Demo requests from the marketing site, and citizens who asked for their data to be deleted.
const Contacts = () => {
  const { data, error, loading, reload } = useRemote(contactService.list);
  const [run, busy] = useAction();
  const [open, setOpen] = useState(null);
  const [note, setNote] = useState('');
  const save = async (r, handled, text) => {
    const res = await run(() => contactService.update(r.id, { handled, note: text || null }), { success: handled ? 'Marked as handled' : 'Opened again', key: 'save' });
    if (res.ok) { setOpen(null); reload(); }
  };
  return (
    <div>
      <PageTop title="Contact Requests" sub="Demo requests from the website, and citizens who asked for their account and data to be deleted. Answer them by email, then mark them as handled." />
      <LoadError error={error} reload={reload} />
      <Card>
        <Table rowKey="id" size="middle" loading={loading} dataSource={data || []} pagination={{ pageSize: 10, hideOnSinglePage: true }} scroll={{ x: 760 }}
          locale={{ emptyText: 'No requests yet' }} columns={[
            { title: 'Received', dataIndex: 'created_at', width: 130, render: at },
            { title: 'Request', dataIndex: 'kind', width: 140, render: (k) => <Pill tone={KIND[k][1]}>{KIND[k][0]}</Pill> },
            { title: 'From', render: (_, r) => <><b style={{ color: 'var(--text)' }}>{r.name}</b><div className="card-sub">{r.organisation}</div><a href={`mailto:${encodeURIComponent(r.email)}`}>{r.email}</a><div className="card-sub">{r.phone}</div></> },
            { title: 'Message', dataIndex: 'message', render: (v, r) => <>{v}{r.note && <div className="card-sub">Note: {r.note}</div>}</> },
            { title: 'Status', width: 170, render: (_, r) => (r.handled_at
              ? <><Pill tone="success">Handled</Pill><div><Button type="link" size="small" style={{ padding: 0 }} onClick={() => save(r, false, r.note)}>Open again</Button></div></>
              : <Button size="small" type="primary" onClick={() => { setOpen(r); setNote(r.note || ''); }}>Mark as handled</Button>) },
          ]} />
      </Card>
      <Modal open={!!open} title={`Mark ${open?.name}'s request as handled`} okText="Mark as handled" confirmLoading={busy === 'save'} onCancel={() => setOpen(null)} onOk={() => save(open, true, note)} destroyOnHidden>
        <Input.TextArea rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} placeholder="What was done? (optional)" aria-label="What was done" />
      </Modal>
    </div>
  );
};
export default Contacts;
