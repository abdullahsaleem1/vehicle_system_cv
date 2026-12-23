import { useEffect, useState } from 'react';
import { Row, Col, Switch, InputNumber, Button, Table, Popconfirm, Alert, Tooltip } from 'antd';
import { SafetyOutlined, DeleteOutlined, TeamOutlined, FieldTimeOutlined, EyeInvisibleOutlined, ReloadOutlined, LockOutlined } from '@ant-design/icons';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import useDataStore from '../../store/dataStore';
import { settingsService } from '../../services/dataService';
import { useAction } from '../../hooks/useData';
import { USE_MOCK_DATA } from '../../config';
import { MODULES, DEFAULT_PERMISSIONS, LOCKED_SUPER, ROLE_LABEL } from '../../data/constants';
import { fmtDate, maskCnic, maskPhone, maskName, fmtDateTime } from '../../utils/format';

// zone admins / officers can never be granted these (they are super-admin-only by design)
const SUPER_ONLY = ['zones', 'privacy', 'users'];

const NOTHING = { detections: 0, reports: 0, cases: 0 };

const Privacy = () => {
  const settings = useDataStore((s) => s.settings);
  const consents = useDataStore((s) => s.consents);
  const detections = useDataStore((s) => s.detections);
  const cases = useDataStore((s) => s.cases);
  const [run, busy] = useAction();
  const [retention, setRetention] = useState(settings.retention);
  const [eligible, setEligible] = useState(NOTHING);
  useEffect(() => {
    let alive = true;
    settingsService.purgePreview().then((n) => alive && setEligible(n)).catch(() => alive && setEligible(NOTHING));
    return () => { alive = false; };
  }, [detections, cases, settings.retention]);
  const waiting = eligible.detections + eligible.reports + eligible.cases;
  const dirty = JSON.stringify(retention) !== JSON.stringify(settings.retention);

  const permCols = [
    { title: 'Module', dataIndex: 'label', render: (v) => <span style={{ color: 'var(--text)' }}>{v}</span> },
    ...['super_admin', 'zone_admin', 'officer'].map((role) => ({
      title: ROLE_LABEL[role], width: 130, align: 'center',
      render: (_, m) => {
        const locked = role === 'super_admin' ? true : SUPER_ONLY.includes(m.key);
        const val = role === 'super_admin' ? true : !!settings.permissions[role][m.key];
        const sw = <Switch checked={val} disabled={locked || !USE_MOCK_DATA} aria-label={`${ROLE_LABEL[role]} ${m.label}`}
          onChange={(v) => run(() => settingsService.setPermission(role, m.key, v), { success: 'Saved. Applies the next time that role signs in.' })} />;
        return locked ? <Tooltip title={role === 'super_admin' ? 'The super admin always keeps full access' : 'Reserved for the super admin'}>{sw}</Tooltip> : sw;
      },
    })),
  ];

  const consentCols = [
    { title: 'Citizen', dataIndex: 'citizen' },
    USE_MOCK_DATA && { title: 'CNIC', dataIndex: 'cnic', render: (v) => <span className="card-sub">{maskCnic(v)}</span> },
    { title: 'Purpose', dataIndex: 'purpose' },
    { title: 'Granted', dataIndex: 'grantedAt', render: (v) => fmtDate(v) },
    { title: 'Status', dataIndex: 'status', render: (v) => <Pill tone={v === 'Active' ? 'success' : 'danger'} dot>{v}</Pill> },
    USE_MOCK_DATA && { title: '', render: (_, c) => <Button size="small" loading={busy === c.id} onClick={() => run(() => settingsService.setConsentStatus(c.id, c.status === 'Active' ? 'Revoked' : 'Active'), { key: c.id, success: `Consent ${c.status === 'Active' ? 'revoked' : 'restored'}` })}>{c.status === 'Active' ? 'Revoke' : 'Restore'}</Button> },
  ].filter(Boolean); // API mode: consent is granted or withdrawn by the citizen in the mobile app

  const retRows = [['detections', 'Detection events (not linked to a case)', 'days'], ['caseExtraDays', 'Closed cases, before they move to the archive', 'days'], ['reports', 'Finished citizen reports', 'days'], ...(USE_MOCK_DATA ? [] : [['gateLog', 'Gate log and visitor passes', 'days']])];

  return (
    <div>
      <PageTop title="Privacy & Compliance" sub="Control who can open which module, how long data is kept, which personal fields are masked, and what citizens have consented to. Every change here is written to the audit log." />

      <Row gutter={[16, 16]}>
        {USE_MOCK_DATA && <Col xs={24} xl={14}>
          <Card>
            <CardHead icon={<TeamOutlined />} title="Role-Based Access Matrix" right={USE_MOCK_DATA
                ? <Popconfirm title="Restore the default permissions?" onConfirm={() => run(() => settingsService.resetPermissions(DEFAULT_PERMISSIONS), { success: 'Defaults restored' })}><Button size="small" icon={<ReloadOutlined />}>Defaults</Button></Popconfirm>
                : <Pill tone="neutral"><LockOutlined /> Enforced by the server</Pill>}
              sub={USE_MOCK_DATA ? 'Changes take effect the next time that role signs in. Sidebar items and direct URLs are both enforced.'
                : 'What each role can open. The server checks every request against the role and zone, so this matrix is shown for reference.'} />
            <Table rowKey="key" size="small" columns={permCols} dataSource={MODULES.filter((m) => !LOCKED_SUPER.includes(m.key) || SUPER_ONLY.includes(m.key) || m.key === 'audit-logs' || m.key === 'dashboard' || m.key === 'help')} pagination={false} />
          </Card>
        </Col>}
        <Col xs={24} xl={USE_MOCK_DATA ? 10 : 24}>
          <Card style={{ marginBottom: 16, height: 'auto' }}>
            <CardHead icon={<EyeInvisibleOutlined />} title="Field Anonymization" sub="Masked for zone admins and in every export. The super admin sees full values on screen." />
            {[['cnic', 'Mask CNIC numbers', maskCnic('35202-1234567-1')], ['phone', 'Mask phone numbers', maskPhone('0300-1234567')], ['citizenName', 'Mask citizen names', maskName('Hira Tariq')]].map(([k, label, ex]) => (
              <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '10px 0', borderBottom: '1px solid var(--border)' }}>
                <div><div style={{ color: 'var(--text)', fontSize: 13.5 }}>{label}</div><div className="card-sub" style={{ fontSize: 11.5 }}>Example: {ex}</div></div>
                <Switch checked={settings.anonymization[k]} aria-label={label} onChange={(v) => run(() => settingsService.update('anonymization', { [k]: v }, `${v ? 'Enabled' : 'Disabled'} masking of ${k}`), { success: 'Masking setting saved' })} />
              </div>
            ))}
          </Card>
          <Card style={{ height: 'auto' }}>
            <CardHead icon={<FieldTimeOutlined />} title="Data Retention" sub="Records past their period are deleted once a day. A closed case moves to an archive file with its pictures and evidence, and can still be read. The audit log cannot be changed, so it is never deleted." />
            <div style={{ display: 'grid', gap: 10 }}>
              {retRows.map(([k, label, unit]) => (
                <div key={k} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10 }}>
                  <span style={{ fontSize: 13, color: 'var(--text-2)' }}>{label}</span>
                  <InputNumber min={7} max={3650} value={retention[k]} suffix={unit} onChange={(v) => setRetention({ ...retention, [k]: v || 7 })} style={{ width: 130 }} aria-label={label} />
                </div>
              ))}
            </div>
            <div style={{ display: 'flex', gap: 10, marginTop: 14, flexWrap: 'wrap' }}>
              <Button type="primary" disabled={!dirty} loading={busy === 'ret'} onClick={() => run(() => settingsService.update('retention', retention, 'Updated retention periods'), { success: 'Retention saved', key: 'ret' })}>Save retention</Button>
              <Popconfirm title="Run the clean-up now?" description={`Detections to delete: ${eligible.detections}. Reports to delete: ${eligible.reports}. Cases to archive: ${eligible.cases}.`} disabled={!waiting} onConfirm={() => run(() => settingsService.runPurge(), { success: (done) => done, key: 'purge' })}>
                <Button danger loading={busy === 'purge'} icon={<DeleteOutlined />} disabled={!waiting}>Purge now ({waiting})</Button>
              </Popconfirm>
            </div>
            {settings.lastPurge && <div className="card-sub" style={{ marginTop: 10 }}>Last purge: {fmtDateTime(settings.lastPurge.at)} removed {settings.lastPurge.removed} records.</div>}
          </Card>
        </Col>
        <Col xs={24}>
          <Card>
            <CardHead icon={<SafetyOutlined />} title="Citizen Consent Records" sub={USE_MOCK_DATA ? 'Consent captured by the mobile app. Revoking stops processing for that purpose.' : 'Consent captured by the mobile app. Citizens grant or withdraw it there; every change is kept as a new record.'} />
            <Table rowKey="id" size="small" columns={consentCols} dataSource={consents} pagination={false} scroll={{ x: 700 }} />
          </Card>
        </Col>
        <Col xs={24}>
          {USE_MOCK_DATA && <Alert type="info" showIcon icon={<LockOutlined />} title="Demo data"
            description={<span>This prototype keeps its data in the browser. <Popconfirm title="Reset all demo data?" description="Cases, alerts, users and settings return to their starting state." onConfirm={() => run(() => settingsService.resetDemo(), { success: 'Demo data reset' })}><a>Reset demo data</a></Popconfirm></span>} />}
        </Col>
      </Row>
    </div>
  );
};

export default Privacy;
