import { useMemo, useState } from 'react';
import { Table, Input, Select, Button } from 'antd';
import { SearchOutlined, PlusOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import { Card, PageTop, StatusStrip } from '../../components/ui/Card';
import { CaseStatusTag, PriorityTag } from '../../components/ui/Tags';
import CaseFormModal from '../../components/common/CaseFormModal';
import { useScoped, useLookups, useUserName, useNow } from '../../hooks/useData';
import { CASE_STATUS_STYLE, CASE_TYPES, PRIORITIES, ROLE_BASE } from '../../data/constants';
import { can } from '../../utils/access';
import { timeAgo } from '../../utils/format';

const Cases = () => {
  const nav = useNavigate();
  const { cases, zones, user } = useScoped();
  const { zoneName } = useLookups();
  const nameOf = useUserName();
  useNow(10000);
  const officer = !can(user, 'cases.manage');
  const [f, setF] = useState({ q: '', status: officer ? 'active' : 'all', priority: 'all', type: 'all', zone: 'all' });
  const [creating, setCreating] = useState(false);
  const base = ROLE_BASE[user.role];

  const rows = useMemo(() => cases.filter((c) =>
    (f.status === 'all' || (f.status === 'active' ? c.status !== 'Closed' : c.status === f.status))
    && (f.priority === 'all' || c.priority === f.priority) && (f.type === 'all' || c.type === f.type) && (f.zone === 'all' || c.zoneId === f.zone)
    && (!f.q || `${c.id} ${c.title}`.toLowerCase().includes(f.q.toLowerCase().trim()))
  ), [cases, f]);

  const columns = [
    { title: 'Case', dataIndex: 'id', width: 100, render: (v) => <b className="mono" style={{ color: 'var(--text)', fontSize: 12.5 }}>{v}</b> },
    { title: 'Title', dataIndex: 'title', render: (v, c) => <div style={{ maxWidth: 360 }}><div style={{ color: 'var(--text)', fontWeight: 500 }}>{v}</div><div className="card-sub" style={{ fontSize: 11.5 }}>{c.type}</div></div> },
    { title: 'Priority', dataIndex: 'priority', width: 100, render: (v) => <PriorityTag priority={v} />, sorter: (a, b) => PRIORITIES.indexOf(a.priority) - PRIORITIES.indexOf(b.priority) },
    { title: 'Status', dataIndex: 'status', width: 130, render: (v) => <CaseStatusTag status={v} /> },
    { title: 'Zone', dataIndex: 'zoneId', width: 90, render: (v) => zoneName(v) },
    ...(officer ? [] : [{ title: 'Officer', dataIndex: 'assignedTo', width: 140, render: (v) => (v ? nameOf(v) : <span style={{ color: 'var(--warning)', fontWeight: 500 }}>Unassigned</span>) }]),
    { title: 'Opened', dataIndex: 'createdAt', width: 100, sorter: (a, b) => a.createdAt - b.createdAt, defaultSortOrder: 'descend', render: (v) => <span style={{ color: 'var(--muted)', fontSize: 12.5 }}>{timeAgo(v)}</span> },
  ];

  return (
    <div>
      <PageTop
        title={officer ? 'My Assigned Cases' : 'Investigation Cases'}
        sub={officer ? 'Cases assigned to you. Start an investigation, add notes and evidence, then submit it for review.' : 'Create cases, assign them to officers and follow them from creation to resolution.'}
        right={!officer && <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>New case</Button>}
      />
      <StatusStrip active={f.status} onSelect={(st) => setF({ ...f, status: f.status === st ? (officer ? 'active' : 'all') : st })}
        items={['Open', 'In Progress', 'Under Review', 'Closed'].map((st) => ({ key: st, label: st, color: CASE_STATUS_STYLE[st].solid, value: cases.filter((c) => (st === 'Open' ? ['Open', 'Re-opened'].includes(c.status) : c.status === st)).length }))} />
      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search case ID or title" style={{ width: 230 }} value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <Select aria-label="Filter by status" value={f.status} onChange={(v) => setF({ ...f, status: v })} style={{ width: 150 }} options={[{ value: 'all', label: 'All statuses' }, { value: 'active', label: 'All active' }, ...['Open', 'Re-opened', 'In Progress', 'Under Review', 'Closed'].map((s) => ({ value: s }))]} />
          <Select aria-label="Filter by priority" value={f.priority} onChange={(v) => setF({ ...f, priority: v })} style={{ width: 140 }} options={[{ value: 'all', label: 'All priorities' }, ...PRIORITIES.map((s) => ({ value: s }))]} />
          <Select aria-label="Filter by type" value={f.type} onChange={(v) => setF({ ...f, type: v })} style={{ width: 170 }} options={[{ value: 'all', label: 'All types' }, ...CASE_TYPES.map((s) => ({ value: s }))]} />
          {zones.length > 1 && <Select aria-label="Filter by zone" value={f.zone} onChange={(v) => setF({ ...f, zone: v })} style={{ width: 130 }} options={[{ value: 'all', label: 'All zones' }, ...zones.map((z) => ({ value: z.id, label: z.name }))]} />}
        </div>
        <Table rowKey="id" size="middle" columns={columns} dataSource={rows} pagination={{ pageSize: 10, showSizeChanger: false }} scroll={{ x: 800 }}
          onRow={(c) => ({ onClick: () => nav(`${base}/cases/${c.id}`), className: 'clickable-row' })} locale={{ emptyText: officer ? 'No cases are assigned to you.' : 'No cases match these filters' }} />
      </Card>
      <CaseFormModal open={creating} onClose={() => setCreating(false)} onCreated={(id) => nav(`${base}/cases/${id}`)} />
    </div>
  );
};

export default Cases;
