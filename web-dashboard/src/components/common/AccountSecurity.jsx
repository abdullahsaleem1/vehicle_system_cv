import { useEffect, useState } from 'react';
import { Modal, Form, Input, Button, Alert, QRCode, Typography, Divider, Spin } from 'antd';
import { SafetyCertificateOutlined, LockOutlined } from '@ant-design/icons';
import { accountService } from '../../services/authService';
import { message } from '../../utils/toast';
import { Pill } from '../ui/Card';

const STRONG = [{ required: true, message: 'Required' }, { min: 8, message: 'At least 8 characters' }, { pattern: /(?=.*\d)(?=.*[A-Za-z])/, message: 'Use letters and digits' }];

const Codes = ({ codes }) => (
  <>
    <Alert type="warning" showIcon style={{ marginBottom: 10 }} title="Save these recovery codes now"
      description="Each one signs you in once if you lose your phone. They will not be shown again." />
    <div className="mono" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px 18px', padding: '12px 16px', background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8, fontSize: 14 }}>
      {codes.map((c) => <span key={c}>{c}</span>)}
    </div>
    <Typography.Text copyable={{ text: codes.join('\n'), tooltips: ['Copy all', 'Copied'] }} style={{ fontSize: 13, display: 'inline-block', marginTop: 8 }}>Copy all codes</Typography.Text>
  </>
);

// Own account: change password, add or remove the authenticator app, replace recovery codes.
const AccountSecurity = ({ open, onClose }) => {
  const [me, setMe] = useState(null);
  const [mode, setMode] = useState(null);       // null | 'setup' | 'codes' | 'disable'
  const [setup, setSetup] = useState(null);
  const [codes, setCodes] = useState(null);
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState(null);
  const [pwForm] = Form.useForm();

  const load = () => accountService.me().then(setMe).catch((e) => setErr(e.message));
  // mounted only while open (see AppHeader), so every opening starts from a clean state
  useEffect(() => { load(); }, []);

  const act = async (key, fn) => {
    setBusy(key); setErr(null);
    try { return await fn(); } catch (e) { setErr(e.message); return null; } finally { setBusy(null); }
  };

  const changePassword = (v) => act('pw', async () => {
    await accountService.changePassword({ current: v.current, next: v.next });
    pwForm.resetFields();
    message.success('Password changed. Other devices have been signed out.');
  });
  const startSetup = () => act('setup', async () => { setSetup(await accountService.startMfa()); setMode('setup'); });
  const confirmSetup = ({ code }) => act('enable', async () => {
    setCodes(await accountService.enableMfa(code)); setMode('codes'); await load();
    message.success('Two-factor sign-in is on');
  });
  const replaceCodes = ({ code }) => act('codes', async () => { setCodes(await accountService.newRecoveryCodes(code)); setMode('codes'); });
  const disable = (v) => act('disable', async () => {
    await accountService.disableMfa(v); setMode(null); await load();
    message.success('Two-factor sign-in turned off');
  });

  return (
    <Modal open={open} onCancel={onClose} footer={null} title="Account security" destroyOnHidden width={520}>
      {!me ? <div style={{ padding: 30, textAlign: 'center' }}>{err ? <Alert type="error" title={err} /> : <Spin />}</div> : (
        <>
          {err && <Alert type="error" showIcon title={err} style={{ margin: '8px 0 12px' }} />}
          <h4 style={{ margin: '10px 0 6px', display: 'flex', alignItems: 'center', gap: 8 }}>
            <SafetyCertificateOutlined /> Two-factor sign-in
            {me.mfa_enabled ? <Pill tone="success">On</Pill> : <Pill tone="neutral">Off</Pill>}
          </h4>
          {mode === 'setup' && setup ? (
            <>
              <p className="card-sub">Scan with your authenticator app, then enter the 6-digit code it shows.</p>
              <div style={{ display: 'flex', gap: 16, alignItems: 'center', flexWrap: 'wrap' }}>
                <QRCode value={setup.uri} size={150} bordered={false} />
                <div style={{ fontSize: 12.5 }} className="card-sub">Key for typing in:<br /><Typography.Text copyable className="mono" style={{ fontSize: 12 }}>{setup.secret}</Typography.Text></div>
              </div>
              <Form layout="inline" onFinish={confirmSetup} style={{ marginTop: 12 }}>
                <Form.Item name="code" rules={[{ required: true, pattern: /^\d{6}$/, message: '6 digits' }]}><Input placeholder="123456" maxLength={6} inputMode="numeric" className="mono" style={{ width: 120 }} /></Form.Item>
                <Button type="primary" htmlType="submit" loading={busy === 'enable'}>Turn on</Button>
                <Button type="text" onClick={() => setMode(null)}>Cancel</Button>
              </Form>
            </>
          ) : mode === 'codes' && codes ? (
            <><Codes codes={codes} /><div style={{ marginTop: 12 }}><Button onClick={() => { setMode(null); setCodes(null); }}>Done</Button></div></>
          ) : mode === 'disable' ? (
            <Form layout="vertical" onFinish={disable} requiredMark={false}>
              <Form.Item name="password" label="Password" rules={[{ required: true }]}><Input.Password autoComplete="current-password" /></Form.Item>
              <Form.Item name="code" label="Code from the app (or a recovery code)" rules={[{ required: true }]}><Input className="mono" /></Form.Item>
              <Button danger htmlType="submit" loading={busy === 'disable'}>Turn off two-factor</Button>
              <Button type="text" onClick={() => setMode(null)} style={{ marginLeft: 8 }}>Cancel</Button>
            </Form>
          ) : me.mfa_enabled ? (
            <>
              <p className="card-sub">Sign-in asks for a code from your authenticator app.{me.mfa_required ? ' Your role requires it.' : ''}</p>
              <Form layout="inline" onFinish={replaceCodes}>
                <Form.Item name="code" rules={[{ required: true, pattern: /^\d{6}$/, message: 'App code' }]}><Input placeholder="App code" maxLength={6} inputMode="numeric" className="mono" style={{ width: 120 }} /></Form.Item>
                <Button htmlType="submit" loading={busy === 'codes'}>New recovery codes</Button>
                {!me.mfa_required && <Button type="link" danger onClick={() => setMode('disable')}>Turn off</Button>}
              </Form>
            </>
          ) : (
            <>
              <p className="card-sub">Add an authenticator app so a stolen password alone cannot open your account.</p>
              <Button type="primary" onClick={startSetup} loading={busy === 'setup'}>Set up authenticator app</Button>
            </>
          )}

          <Divider />
          <h4 style={{ margin: '0 0 8px', display: 'flex', alignItems: 'center', gap: 8 }}><LockOutlined /> Change password</h4>
          <Form form={pwForm} layout="vertical" onFinish={changePassword} requiredMark={false}>
            <Form.Item name="current" label="Current password" rules={[{ required: true }]}><Input.Password autoComplete="current-password" /></Form.Item>
            <Form.Item name="next" label="New password" rules={STRONG}><Input.Password autoComplete="new-password" /></Form.Item>
            <Form.Item name="confirm" label="Repeat new password" dependencies={['next']}
              rules={[{ required: true }, ({ getFieldValue }) => ({ validator: (_, v) => (!v || v === getFieldValue('next') ? Promise.resolve() : Promise.reject(new Error('Passwords do not match'))) })]}>
              <Input.Password autoComplete="new-password" />
            </Form.Item>
            <Button type="primary" htmlType="submit" loading={busy === 'pw'}>Change password</Button>
            <div className="card-sub" style={{ fontSize: 12, marginTop: 8 }}>Changing it signs you out on every other device.</div>
          </Form>
        </>
      )}
    </Modal>
  );
};

export default AccountSecurity;
