import { useState } from 'react';
import { Button, Table } from 'antd';
import { PlusOutlined } from '@ant-design/icons';
import { Card, EmptyState, PageTop, Pill } from '../../components/ui/Card';
import useRemote from '../../hooks/useRemote';
import { useLookups, useRoleNav } from '../../hooks/useData';
import { incidentService } from '../../services/dataService';
import { at, LoadError } from '../gates/parts';
import { IncidentForm, KINDS } from './parts';

const SIZE = 25;

const Incidents = () => {
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState(false);
  const { data, error, loading, reload } = useRemote(() => incidentService.list({ page, page_size: SIZE }), [page]);
  const { zoneName } = useLookups();
  const go = useRoleNav();
  const columns = [
    { title: 'Reference', width: 170, dataIndex: 'reference', render: (v, i) => <button type="button" className="view-all" onClick={() => go(`incidents/${i.id}`)}>{v}</button> },
    { title: 'What happened', dataIndex: 'kind', width: 140, render: (k) => <Pill tone="primary">{KINDS[k]}</Pill> },
    { title: 'When', dataIndex: 'occurred_at', width: 130, render: at },
    { title: 'Where', width: 230, render: (_, i) => <>{i.address || zoneName(i.zone_id)}{i.address && <div className="card-sub">{zoneName(i.zone_id)}</div>}</> },
    { title: 'Details', dataIndex: 'description', ellipsis: true },
    { title: 'Case', dataIndex: 'case_number', width: 170, render: (c) => c || <span className="card-sub">None yet</span> },
  ];
  return (
    <div>
      <PageTop title="Incidents" sub="Give a place and a time to see which vehicles were there, and which of them to check first."
        right={<Button type="primary" icon={<PlusOutlined />} onClick={() => setOpen(true)}>Record an incident</Button>} />
      <LoadError error={error} reload={reload} />
      <Card style={{ height: 'auto' }} padding={0}>
        <Table rowKey="id" columns={columns} dataSource={data?.items || []} loading={loading} scroll={{ x: 860 }}
          locale={{ emptyText: <EmptyState title="No incidents recorded" sub="Record a robbery, theft or crash to search the cameras around it." /> }}
          pagination={{ current: page, pageSize: SIZE, total: data?.total || 0, onChange: setPage, hideOnSinglePage: true, showSizeChanger: false }} />
      </Card>
      <IncidentForm open={open} onClose={() => setOpen(false)} onSaved={(i) => go(`incidents/${i.id}`)} />
    </div>
  );
};
export default Incidents;
