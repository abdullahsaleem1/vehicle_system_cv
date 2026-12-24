import { useState } from 'react';
import { Button, Select, Spin, Table } from 'antd';
import { CheckCircleFilled, CloseCircleFilled, FilePdfOutlined, MinusCircleOutlined, WarningFilled } from '@ant-design/icons';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import useAuthStore from '../../store/authStore';
import useRemote from '../../hooks/useRemote';
import { useAction, useLookups } from '../../hooks/useData';
import { gateService, governanceService } from '../../services/dataService';
import { downloadReadinessPdf } from '../../utils/export';
import { LoadError, at } from '../gates/parts';

const ICON = {
  ok: <CheckCircleFilled style={{ color: 'var(--success)' }} />, attention: <WarningFilled style={{ color: 'var(--warning)' }} />,
  problem: <CloseCircleFilled style={{ color: 'var(--danger)' }} />, none: <MinusCircleOutlined style={{ color: 'var(--muted)' }} />,
};
const SAYS = { ok: 'Good', attention: 'Needs attention', problem: 'Problem', none: 'Nothing to judge' };
const ORDER = ['problem', 'attention', 'ok', 'none'];
const yes = (v) => (v ? 'Yes' : <Pill tone="danger">Missing</Pill>);

const CAMERAS = [
  { title: 'Camera', dataIndex: 'name', render: (v, c) => <>{v}{c.gate && <div className="card-sub">{c.gate}</div>}</> },
  { title: 'Now', width: 170, render: (_, c) => (c.silent ? <Pill tone="warning">No vehicle for 24 h</Pill> : c.working ? <Pill tone="success">Works</Pill> : <Pill tone="danger">Not working</Pill>) },
  { title: 'Worked', dataIndex: 'uptime', width: 100, align: 'right', sorter: (a, b) => a.uptime - b.uptime, defaultSortOrder: 'ascend', render: (v) => `${v}%` },
  { title: 'Hours off', dataIndex: 'hours_down', width: 110, align: 'right' },
  { title: 'Times off', dataIndex: 'times_down', width: 100, align: 'right' },
  { title: 'Last vehicle', dataIndex: 'last_vehicle_at', width: 140, render: at },
];
const GATES = [
  { title: 'Gate', dataIndex: 'name' },
  { title: 'Entry camera', dataIndex: 'entry_camera', width: 120, render: yes },
  { title: 'Exit camera', dataIndex: 'exit_camera', width: 120, render: yes },
  { title: 'Guard accounts', dataIndex: 'guards', width: 130, align: 'right' },
  { title: 'Entries', dataIndex: 'entries', width: 90, align: 'right', render: (v) => v.toLocaleString() },
  { title: 'Exits', dataIndex: 'exits', width: 90, align: 'right', render: (v) => v.toLocaleString() },
  { title: 'Days without a record', dataIndex: 'days_without_record', width: 190, render: (d) => (d.length ? <Pill tone="danger">{d.length}: {d.slice(0, 2).join(', ')}{d.length > 2 && ' …'}</Pill> : 'None') },
];

// What a police audit of the society asks for, from the system's own records.
const Readiness = () => {
  const user = useAuthStore((s) => s.user);
  const { zoneName } = useLookups();
  const [society, setSociety] = useState('all');
  const [days, setDays] = useState(30);
  const [run, busy] = useAction();
  const societies = useRemote(gateService.societies).data || [];
  const { data: r, error, loading, reload } = useRemote(() => governanceService.readiness({ society_id: society === 'all' ? undefined : society, days }), [society, days]);
  const count = (s) => r.checks.filter((c) => c.status === s).length;
  // One society in reach: the report carries its name without being asked
  const place = r && (r.society?.name || (societies.length === 1 && user.role !== 'super_admin' ? societies[0].name : 'All zones'));

  return (
    <div>
      <PageTop title="Security Report" sub="Whether the cameras, gates, records and answers are in order, as an audit of the society asks. Every figure comes from the system's own records."
        right={(
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {societies.length > 1 || user.role === 'super_admin' ? (
              <Select value={society} onChange={setSociety} style={{ width: 180 }} aria-label="Society"
                options={[{ value: 'all', label: 'All zones' }, ...societies.map((s) => ({ value: s.id, label: s.name }))]} />
            ) : null}
            <Select value={days} onChange={setDays} style={{ width: 140 }} aria-label="Period"
              options={[7, 30, 90, 365].map((d) => ({ value: d, label: d === 365 ? 'Last year' : `Last ${d} days` }))} />
            <Button type="primary" icon={<FilePdfOutlined />} disabled={!r} loading={!!busy}
              onClick={() => run(() => downloadReadinessPdf(r, { place, by: user.name, zoneName }))}>Download PDF</Button>
          </div>
        )} />
      <LoadError error={error} reload={reload} />
      {!r && loading && <div style={{ textAlign: 'center', padding: 60 }}><Spin size="large" /></div>}
      {r && (
        <div style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 1fr)', gap: 16, opacity: loading ? 0.6 : 1 }}>
          <Card style={{ height: 'auto' }}>
            <CardHead title={place} sub={`${at(r.since)} to ${at(r.until)}. ${ORDER.filter((s) => count(s)).map((s) => `${SAYS[s]}: ${count(s)}`).join(' · ')}`} />
            {[...r.checks].sort((a, b) => ORDER.indexOf(a.status) - ORDER.indexOf(b.status)).map((c) => (
              <div key={c.key} className="check-row">
                <span style={{ fontSize: 18 }} role="img" aria-label={SAYS[c.status]}>{ICON[c.status]}</span>
                <div style={{ minWidth: 0 }}>
                  <b>{c.title}</b>
                  <div>{c.finding}</div>
                  {c.action && <div className="card-sub">What to do: {c.action}</div>}
                </div>
              </div>
            ))}
          </Card>
          <Card style={{ height: 'auto' }} padding={0}>
            <Table rowKey="id" size="small" title={() => <b>Cameras</b>} columns={CAMERAS} dataSource={r.cameras} scroll={{ x: 760 }} pagination={{ pageSize: 15, hideOnSinglePage: true, showSizeChanger: false }} />
          </Card>
          {r.gates.length > 0 && (
            <Card style={{ height: 'auto' }} padding={0}>
              <Table rowKey="id" size="small" title={() => <b>Gates and their records</b>} columns={GATES} dataSource={r.gates} scroll={{ x: 860 }} pagination={false} />
            </Card>
          )}
          <p className="card-sub">The system cannot see how many trained guards are on duty, vehicle and body scanners, or the state of the boundary wall. The PDF has lines to write these by hand.</p>
        </div>
      )}
    </div>
  );
};
export default Readiness;
