import { useMemo, useState } from 'react';
import { Table, Button, Modal, Form, Input, Select, Space, Popconfirm, Tooltip } from 'antd';
import { PlusOutlined, EditOutlined, KeyOutlined, StopOutlined, CheckCircleOutlined, SearchOutlined, SafetyCertificateOutlined, UnlockOutlined } from '@ant-design/icons';
import { Card, PageTop, Pill, StatusStrip } from '../../components/ui/Card';
import useDataStore from '../../store/dataStore';
import useAuthStore from '../../store/authStore';
import { useLookups, useAction } from '../../hooks/useData';
import useRemote from '../../hooks/useRemote';
import { gateService, userService } from '../../services/dataService';
import { ROLE_LABEL, ZONE_ROLES } from '../../data/constants';
import { fmtDate, fmtTime } from '../../utils/format';
import { USE_MOCK_DATA } from '../../config';

const ROLE_TONE = { super_admin: 'purple', society_admin: 'purple', zone_admin: 'primary', operator: 'primary', guard: 'warning', officer: 'success', auditor: 'neutral' };
const SOCIETY_ROLES = ['society_admin', 'auditor'];

// UC-01 alternative flow: only the super admin provisions accounts.
const Users = () => {
  const users = useDataStore((s) => s.users);
  const zones = useDataStore((s) => s.zones);
  const [run, busy] = useAction();
  const me = useAuthStore((s) => s.user);
  const { zoneName } = useLookups();
  const [q, setQ] = useState('');
  const [role, setRole] = useState('all');
  const [edit, setEdit] = useState(null);
  const [reset, setReset] = useState(null);
  const [newPass, setNewPass] = useState('');
  const [form] = Form.useForm();
  const societies = useRemote(() => (USE_MOCK_DATA ? [] : gateService.societies()));
  const gates = useRemote(() => (USE_MOCK_DATA ? [] : gateService.gates()));
  const role_ = Form.useWatch('role', form);
  const owner = me.role === 'super_admin';
  // nobody can make an account as strong as their own, except the super admin
  const givable = Object.entries(ROLE_LABEL).filter(([r]) => r !== 'super_admin' && (owner || r !== 'society_admin')).map(([value, label]) => ({ value, label }));
  const place = (u) => {
    if (u.role === 'super_admin') return 'Everywhere';
    if (SOCIETY_ROLES.includes(u.role)) return societies.data?.find((s) => s.id === u.societyId)?.name || '-';
    if (u.role === 'guard') return (u.gateIds || []).map((id) => gates.data?.find((g) => g.id === id)?.name).filter(Boolean).join(', ') || '-';
    return (u.zoneIds?.length ? u.zoneIds : [u.zoneId]).filter(Boolean).map(zoneName).join(', ') || '-';
  };

  const rows = useMemo(() => users.filter((u) => (role === 'all' || u.role === role) && (!q || `${u.name} ${u.email}`.toLowerCase().includes(q.toLowerCase().trim()))), [users, q, role]);

  const open = (u) => setEdit(u);
  const initial = edit && edit !== 'new' ? { name: edit.name, email: edit.email, phone: edit.phone, role: edit.role, zoneId: edit.zoneId, zoneIds: edit.zoneIds || [], gateIds: edit.gateIds || [], societyId: edit.societyId } : { role: 'officer' };
  const save = async (v) => {
    if (edit === 'new') {
      const r = await run(() => userService.create(v), { success: `${v.name} can now sign in with the temporary password`, key: 'save', quiet: true });
      if (!r.ok) { form.setFields([{ name: 'email', errors: [r.error.message] }]); return; }
    } else {
      const r = await run(() => userService.update(edit.id, USE_MOCK_DATA
        ? { name: v.name, phone: v.phone, zoneId: edit.role === 'super_admin' ? null : v.zoneId }
        : { name: v.name, ...(edit.role === 'super_admin' ? {} : { zoneIds: v.zoneIds, gateIds: v.gateIds, societyId: v.societyId }) }), { success: 'Account updated', key: 'save' });
      if (!r.ok) return;
    }
    setEdit(null);
  };

  const columns = [
    { title: 'User', dataIndex: 'name', render: (v, u) => <div><b style={{ color: 'var(--text)' }}>{v}</b>{u.id === me.id && <span className="card-sub"> (you)</span>}<div className="card-sub" style={{ fontSize: 11.5 }}>{u.email}</div></div> },
    { title: 'Role', dataIndex: 'role', width: 130, render: (v) => <Pill tone={ROLE_TONE[v]}>{ROLE_LABEL[v]}</Pill> },
    { title: 'Works at', width: 170, render: (_, u) => place(u) },
    { title: 'Phone', dataIndex: 'phone', width: 130 },
    ...(USE_MOCK_DATA ? [] : [{ title: 'Sign-in', width: 150, render: (_, u) => (
      u.lockedUntil && u.lockedUntil > Date.now() ? <Pill tone="danger" dot>Locked until {fmtTime(u.lockedUntil).slice(0, 5)}</Pill>
        : u.mfaEnabled ? <Pill tone="success">Two-factor on</Pill>
          : u.mfaRequired ? <Tooltip title="Sets up an authenticator app at the next sign-in"><Pill tone="warning">Two-factor pending</Pill></Tooltip>
            : <span className="card-sub">Password only</span>) }]),
    { title: 'Created', dataIndex: 'createdAt', width: 110, render: (v) => <span className="card-sub">{fmtDate(v)}</span> },
    { title: 'Status', dataIndex: 'active', width: 100, render: (v) => <Pill tone={v ? 'success' : 'danger'} dot>{v ? 'Active' : 'Deactivated'}</Pill> },
    { title: '', width: 190, render: (_, u) => (
      <Space size={4}>
        <Tooltip title="Edit"><Button size="small" icon={<EditOutlined />} onClick={() => open(u)} aria-label={`Edit ${u.name}`} /></Tooltip>
        <Tooltip title="Reset password"><Button size="small" icon={<KeyOutlined />} onClick={() => { setReset(u); setNewPass(''); }} aria-label={`Reset password for ${u.name}`} /></Tooltip>
        {!USE_MOCK_DATA && u.mfaEnabled && u.id !== me.id && (
          <Popconfirm title={`Reset two-factor for ${u.name}?`} description="Use this when they lost their phone. They are signed out and set up the app again at their next sign-in."
            onConfirm={() => run(() => userService.resetMfa(u.id), { success: 'Two-factor reset' })}>
            <Tooltip title="Reset two-factor"><Button size="small" icon={<SafetyCertificateOutlined />} aria-label={`Reset two-factor for ${u.name}`} /></Tooltip>
          </Popconfirm>)}
        {!USE_MOCK_DATA && u.lockedUntil && u.lockedUntil > Date.now() && (
          <Tooltip title="Unlock account"><Button size="small" icon={<UnlockOutlined />} onClick={() => run(() => userService.unlock(u.id), { success: `${u.name} can sign in again` })} aria-label={`Unlock ${u.name}`} /></Tooltip>)}
        {u.id !== me.id && (
          <Popconfirm title={`${u.active ? 'Deactivate' : 'Reactivate'} ${u.name}?`} description={u.active ? 'They will no longer be able to sign in.' : undefined} onConfirm={() => run(() => userService.toggleActive(u.id), { success: u.active ? 'Account deactivated' : 'Account reactivated' })}>
            <Tooltip title={u.active ? 'Deactivate' : 'Reactivate'}><Button size="small" danger={u.active} icon={u.active ? <StopOutlined /> : <CheckCircleOutlined />} aria-label={`${u.active ? 'Deactivate' : 'Reactivate'} ${u.name}`} /></Tooltip>
          </Popconfirm>)}
      </Space>) },
  ];

  return (
    <div>
      <PageTop title="User Management" sub="Create staff accounts, choose the zones, gates or society they work in, and turn access off at once. New users sign in with a temporary password; administrators also set up an authenticator app."
        right={<Button type="primary" icon={<PlusOutlined />} onClick={() => open('new')}>Add user</Button>} />
      <StatusStrip active={role} onSelect={(r) => setRole(role === r ? 'all' : r)}
        items={Object.entries(ROLE_LABEL).map(([key, label]) => ({ key, label, color: ROLE_TONE[key] === 'neutral' ? 'var(--subtle)' : `var(--${ROLE_TONE[key]})`, value: users.filter((u) => u.role === key).length }))} />
      <Card>
        <div className="toolbar">
          <Input allowClear prefix={<SearchOutlined />} placeholder="Search name or email" style={{ width: 240 }} value={q} onChange={(e) => setQ(e.target.value)} />
          <Select value={role} onChange={setRole} style={{ width: 160 }} options={[{ value: 'all', label: 'All roles' }, ...Object.entries(ROLE_LABEL).map(([value, label]) => ({ value, label }))]} />
        </div>
        <Table rowKey="id" size="middle" columns={columns} dataSource={rows} pagination={{ pageSize: 10, showSizeChanger: false }} scroll={{ x: 850 }} />
      </Card>

      <Modal open={!!edit} onCancel={() => setEdit(null)} onOk={() => form.submit()} confirmLoading={busy === 'save'} destroyOnHidden okText={edit === 'new' ? 'Create account' : 'Save changes'} title={edit === 'new' ? 'Add user' : `Edit ${edit?.name}`}>
        <Form form={form} layout="vertical" initialValues={initial} onFinish={save} requiredMark={false} style={{ marginTop: 14 }}>
          <Form.Item name="name" label="Full name" rules={[{ required: true, message: 'Name is required' }]}><Input /></Form.Item>
          <Form.Item name="email" label="Email" rules={[{ required: true, message: 'Email is required' }, { type: 'email', message: 'Enter a valid email' }]}><Input disabled={edit !== 'new'} placeholder="name@ivvsp.gov" /></Form.Item>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', columnGap: 14 }}>
            <Form.Item name="role" label="Role" rules={[{ required: true }]}><Select disabled={edit !== 'new'} options={edit === 'new' ? givable : [{ value: edit?.role, label: ROLE_LABEL[edit?.role] }]} /></Form.Item>
            {!USE_MOCK_DATA && ZONE_ROLES.includes(role_) && <Form.Item name="zoneIds" label="Zones" rules={[{ required: true, message: 'Choose at least one zone' }]}><Select mode="multiple" placeholder="Select zones" optionFilterProp="label" options={zones.map((z) => ({ value: z.id, label: z.name }))} /></Form.Item>}
            {role_ === 'guard' && <Form.Item name="gateIds" label="Gates" rules={[{ required: true, message: 'Choose at least one gate' }]}><Select mode="multiple" placeholder="Select gates" optionFilterProp="label" options={(gates.data || []).map((g) => ({ value: g.id, label: g.name }))} /></Form.Item>}
            {SOCIETY_ROLES.includes(role_) && <Form.Item name="societyId" label="Society" rules={[{ required: true, message: 'Choose the society' }]}><Select placeholder="Select society" options={(societies.data || []).map((s) => ({ value: s.id, label: s.name }))} /></Form.Item>}
            {USE_MOCK_DATA && <Form.Item noStyle shouldUpdate={(a, b) => a.role !== b.role}>
              {({ getFieldValue }) => (
                <Form.Item name="zoneId" label="Zone" rules={[{ required: getFieldValue('role') !== 'super_admin', message: 'Assign a zone' }]}>
                  <Select disabled={getFieldValue('role') === 'super_admin'} placeholder="Select zone" options={zones.map((z) => ({ value: z.id, label: z.name }))} />
                </Form.Item>
              )}
            </Form.Item>}
          </div>
          <Form.Item name="phone" label="Mobile number" rules={[{ required: true, message: 'Phone is required' }, { pattern: /^03\d{2}-?\d{7}$/, message: 'Use a Pakistani mobile number, e.g. 0300-1234567' }]}><Input placeholder="0300-1234567" /></Form.Item>
          {edit === 'new' && <Form.Item name="password" label="Temporary password" rules={[{ required: true, message: 'Set a temporary password' }, { min: 8, message: 'At least 8 characters' }, { pattern: /(?=.*\d)(?=.*[A-Za-z])/, message: 'Use letters and digits' }]}><Input.Password autoComplete="new-password" /></Form.Item>}
        </Form>
      </Modal>

      <Modal open={!!reset} onCancel={() => setReset(null)} title={`Reset password for ${reset?.name}`} okText="Reset password" okButtonProps={{ disabled: newPass.length < 8 || !/\d/.test(newPass) || !/[A-Za-z]/.test(newPass) }} confirmLoading={busy === 'reset'} destroyOnHidden
        onOk={async () => { const r = await run(() => userService.resetPassword(reset.id, newPass), { success: 'Password reset', key: 'reset' }); if (r.ok) setReset(null); }}>
        <Input.Password style={{ marginTop: 12 }} placeholder="New temporary password (8+ characters, letters and digits)" value={newPass} onChange={(e) => setNewPass(e.target.value)} autoComplete="new-password" />
      </Modal>
    </div>
  );
};

export default Users;
