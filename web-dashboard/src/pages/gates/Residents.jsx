import { useState } from 'react';
import { Table, Button, Popconfirm, Space } from 'antd';
import { Card, PageTop, Pill, StatusStrip } from '../../components/ui/Card';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { gateService } from '../../services/dataService';
import { LoadError, at } from './parts';

const STATUS = { pending: ['Waiting', 'warning'], approved: ['Approved', 'success'], rejected: ['Not approved', 'neutral'] };

const Residents = () => {
  const [show, setShow] = useState('pending');
  const [run, busy] = useAction();
  const { data, error, loading, reload } = useRemote(gateService.residents);
  const decide = async (m, approve) => {
    const r = await run(() => gateService.decideResident(m.id, approve), { success: approve ? `${m.citizen_name} is now a resident` : 'Request turned down', key: m.id });
    if (r.ok) reload();
  };
  const all = data || [];
  const columns = [
    { title: 'Name', dataIndex: 'citizen_name', render: (v) => <b style={{ color: 'var(--text)' }}>{v}</b> },
    { title: 'Society', dataIndex: 'society_name' },
    { title: 'House', dataIndex: 'unit' },
    { title: 'Asked', dataIndex: 'created_at', width: 130, render: at },
    { title: 'Status', dataIndex: 'status', width: 130, render: (v) => <Pill tone={STATUS[v][1]} dot>{STATUS[v][0]}</Pill> },
    { title: '', width: 190, render: (_, m) => (
      <Space size={6}>
        {m.status !== 'approved' && <Button size="small" type="primary" loading={busy === m.id} onClick={() => decide(m, true)}>Approve</Button>}
        {m.status !== 'rejected' && (
          <Popconfirm title={m.status === 'approved' ? 'Remove this resident?' : 'Turn this request down?'} description={m.status === 'approved' ? 'They can no longer make passes, and their cars count as visitors.' : undefined} onConfirm={() => decide(m, false)}>
            <Button size="small" danger>{m.status === 'approved' ? 'Remove' : 'Turn down'}</Button>
          </Popconfirm>)}
      </Space>) },
  ];
  return (
    <div>
      <PageTop title="Residents" sub="People who asked in the app to be listed as residents. Once approved, they can make visitor passes, and their verified vehicles are logged as residents' cars." />
      <StatusStrip active={show} onSelect={setShow} items={Object.entries(STATUS).map(([key, [label, tone]]) => ({ key, label, color: tone === 'neutral' ? 'var(--subtle)' : `var(--${tone})`, value: all.filter((m) => m.status === key).length }))} />
      <Card>
        <LoadError error={error} reload={reload} />
        <Table rowKey="id" size="middle" loading={loading} columns={columns} dataSource={all.filter((m) => m.status === show)} pagination={{ pageSize: 15, showSizeChanger: false, hideOnSinglePage: true }} scroll={{ x: 800 }} />
      </Card>
    </div>
  );
};

export default Residents;
