import { useMemo, useState } from 'react';
import { Table, Select, Input, DatePicker, Button, Space, Tag, Tooltip, Alert } from 'antd';
import { message } from '../../utils/toast';
import { SearchOutlined, FileExcelOutlined, FilePdfOutlined, SafetyCertificateOutlined, LockOutlined } from '@ant-design/icons';
import { Card, PageTop, Pill } from '../../components/ui/Card';
import { useScoped, useLookups } from '../../hooks/useData';
import useDataStore from '../../store/dataStore';
import { auditService } from '../../services/dataService';
import { verifyChain } from '../../utils/chain';
import { downloadCsv, downloadTablePdf } from '../../utils/export';
import { fmtDateTime } from '../../utils/format';
import { ROLE_LABEL } from '../../data/constants';
import { USE_MOCK_DATA } from '../../config';

const { RangePicker } = DatePicker;
const ACTION_COLOR = (a) => (a.includes('FAILED') || a.includes('REMOVE') || a.includes('DELETE') || a.includes('DEACTIVATE') || a.includes('PURGE') ? 'red' : a.includes('CREATE') || a.includes('ADD') || a.includes('LOGIN') ? 'green' : a.includes('EXPORT') || a.includes('PERMISSION') || a.includes('SETTINGS') ? 'gold' : 'blue');

const AuditLogs = () => {
  const { auditLogs, user } = useScoped();
  const allLogs = useDataStore((s) => s.auditLogs);
  const { zoneName } = useLookups();
  const [f, setF] = useState({ q: '', action: 'all', userId: 'all', range: null });
  const [integrity, setIntegrity] = useState(null);

  const actions = useMemo(() => [...new Set(auditLogs.map((l) => l.action))].sort(), [auditLogs]);
  const people = useMemo(() => [...new Map(auditLogs.map((l) => [l.userId, l.userName])).entries()], [auditLogs]);
  const rows = useMemo(() => auditLogs.filter((l) =>
    (f.action === 'all' || l.action === f.action) && (f.userId === 'all' || l.userId === f.userId)
    && (!f.range || (l.ts >= f.range[0].startOf('day').valueOf() && l.ts <= f.range[1].endOf('day').valueOf()))
    && (!f.q || `${l.resource} ${l.details} ${l.userName}`.toLowerCase().includes(f.q.toLowerCase().trim()))
  ), [auditLogs, f]);

  const exportCols = [
    { title: 'Log ID', value: (l) => l.id }, { title: 'Timestamp', value: (l) => fmtDateTime(l.ts) }, { title: 'User', value: (l) => l.userName },
    { title: 'Role', value: (l) => ROLE_LABEL[l.role] || l.role }, { title: 'Zone', value: (l) => (l.zoneId ? zoneName(l.zoneId) : '-') },
    { title: 'Action', value: (l) => l.action }, { title: 'Resource', value: (l) => l.resource }, { title: 'Details', value: (l) => l.details }, { title: 'IP', value: (l) => l.ip },
  ];
  const doExport = async (kind) => {
    if (!rows.length) { message.info('There is nothing to export for these filters.'); return; }
    auditService.logExport('audit logs', rows.length);
    if (kind === 'csv') downloadCsv('ivvsp-audit-logs', exportCols, rows);
    else await downloadTablePdf({ name: 'ivvsp-audit-logs', title: 'IVVSP Audit Log Report', subtitle: `${rows.length} entries · requested by ${user.name}`, columns: exportCols, rows });
    message.success(`Exported ${rows.length} entries`);
  };
  // API mode: the server re-computes the whole chain in the database (every entry, not just the ones loaded here)
  const [checking, setChecking] = useState(false);
  const verify = async () => {
    if (USE_MOCK_DATA) { setIntegrity(verifyChain(allLogs)); return; }
    setChecking(true);
    try {
      const r = await auditService.verifyChain();
      setIntegrity({ ok: r.ok, count: r.checked, brokenAt: r.broken_at_id ? `LOG-${String(r.broken_at_id).padStart(5, '0')}` : null });
    } catch (e) { message.error(e.message); } finally { setChecking(false); }
  };

  const columns = [
    { title: 'Time', dataIndex: 'ts', width: 170, sorter: (a, b) => a.ts - b.ts, defaultSortOrder: 'descend', render: (v) => <span style={{ fontSize: 12.5, color: 'var(--text-2)' }}>{fmtDateTime(v)}</span> },
    { title: 'User', dataIndex: 'userName', width: 150, render: (v, l) => <div>{v}<div className="card-sub" style={{ fontSize: 11 }}>{ROLE_LABEL[l.role] || l.role}</div></div> },
    { title: 'Action', dataIndex: 'action', width: 190, render: (v) => <Tag color={ACTION_COLOR(v)} variant="outlined" style={{ marginInlineEnd: 0, fontFamily: 'var(--mono)', fontSize: 11.5 }}>{v}</Tag> },
    { title: 'Resource', dataIndex: 'resource', width: 130, render: (v) => <span className="mono" style={{ fontSize: 12 }}>{v}</span> },
    { title: 'Details', dataIndex: 'details', render: (v) => <span style={{ color: 'var(--text-2)', fontSize: 12.5 }}>{v}</span> },
    { title: 'Zone', dataIndex: 'zoneId', width: 90, render: (v) => (v ? zoneName(v) : <span className="card-sub">{USE_MOCK_DATA ? 'System' : '-'}</span>) },
    { title: 'IP', dataIndex: 'ip', width: 110, render: (v) => <span className="card-sub mono" style={{ fontSize: 11.5 }}>{v}</span> },
  ];

  return (
    <div>
      <PageTop title="Audit Logs" sub={user.role === 'super_admin' ? 'Every significant action across the platform. Entries are append-only and cannot be edited or deleted.' : 'Actions in the places you are responsible for, and your own activity. Entries are append-only and cannot be edited or deleted.'}
        right={<Pill tone="neutral"><LockOutlined /> Append-only · hash-chained</Pill>} />
      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search resource or details" style={{ width: 220 }} value={f.q} onChange={(e) => setF({ ...f, q: e.target.value })} />
          <Select aria-label="Filter by user" showSearch value={f.userId} onChange={(v) => setF({ ...f, userId: v })} style={{ width: 160 }} optionFilterProp="label" options={[{ value: 'all', label: 'All users' }, ...people.map(([value, label]) => ({ value, label }))]} />
          <Select aria-label="Filter by action" showSearch value={f.action} onChange={(v) => setF({ ...f, action: v })} style={{ width: 200 }} options={[{ value: 'all', label: 'All actions' }, ...actions.map((a) => ({ value: a }))]} />
          <RangePicker aria-label="Filter by date" onChange={(r) => setF({ ...f, range: r })} />
          <span style={{ flex: 1 }} />
          <Space wrap>
            {(USE_MOCK_DATA ? user.role === 'super_admin' : true) && (
              <Tooltip title="Re-computes the hash chain to prove no entry was altered or removed">
                <Button icon={<SafetyCertificateOutlined />} loading={checking} onClick={verify}>Verify integrity</Button>
              </Tooltip>
            )}
            <Button icon={<FileExcelOutlined />} onClick={() => doExport('csv')}>CSV</Button>
            <Button icon={<FilePdfOutlined />} onClick={() => doExport('pdf')}>PDF</Button>
          </Space>
        </div>
        {integrity && (
          <Alert role="status" showIcon closable onClose={() => setIntegrity(null)} style={{ marginBottom: 14 }} type={integrity.ok ? 'success' : 'error'}
            title={integrity.ok ? `Integrity verified: all ${integrity.count} entries match their hash chain.` : `Tampering detected at ${integrity.brokenAt}. The chain is broken.`} />
        )}
        <Table rowKey="id" size="small" columns={columns} dataSource={rows} pagination={{ pageSize: 12, showSizeChanger: false, showTotal: (t) => `${t} entries` }} scroll={{ x: 950 }} locale={{ emptyText: 'No log entries match these filters' }} />
      </Card>
    </div>
  );
};

export default AuditLogs;
