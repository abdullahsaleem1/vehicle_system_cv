import { useState, useEffect } from 'react';
import { Form, Input, Button, Alert, Grid, QRCode, Typography } from 'antd';
import { MailOutlined, LockOutlined, SafetyCertificateOutlined, ArrowLeftOutlined, VideoCameraOutlined, ApartmentOutlined, AuditOutlined } from '@ant-design/icons';
import { useNavigate, useSearchParams, Navigate } from 'react-router-dom';
import logo from '../../assets/logo.png';
import { message } from '../../utils/toast';
import { authService, accountService } from '../../services/authService';
import useAuthStore from '../../store/authStore';
import { ROLE_BASE } from '../../data/constants';
import { homePath } from '../../components/layout/menuConfig';
import { USE_MOCK_AUTH, REQUIRE_OTP, MOCK_OTP } from '../../config';

const FEATURES = [
  [<VideoCameraOutlined key="v" />, 'Real-time plate recognition', 'Detections, vehicle attributes and watchlist matches from every camera.'],
  [<ApartmentOutlined key="a" />, 'Zone-based access', 'Each officer sees only the zone and cases they are responsible for.'],
  [<AuditOutlined key="u" />, 'Tamper-evident audit trail', 'Every action is recorded in a hash-chained log.'],
];
const DEMO_ACCOUNTS = [['super@test.com', 'Super Admin'], ['zone@test.com', 'Zone Admin · Zone A'], ['officer@test.com', 'Field Officer']];

const Login = () => {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { setAuth, isAuthenticated, user: signedIn } = useAuthStore();
  const [form] = Form.useForm();
  const wide = Grid.useBreakpoint().lg !== false;
  const [loading, setLoading] = useState(false);
  // credentials -> otp (app code) | setup (add the app) -> codes (recovery codes, shown once); forgot -> reset
  const [step, setStep] = useState('credentials');
  const [phone, setPhone] = useState('');
  const [setup, setSetup] = useState(null);         // { secret, uri, account }
  const [recovery, setRecovery] = useState(null);   // { codes, result }
  const [useRecovery, setUseRecovery] = useState(false);
  const [resetEmail, setResetEmail] = useState('');
  const [otp, setOtp] = useState('');
  const [error, setError] = useState(params.get('expired') ? { text: 'Your session has ended. Please sign in again.', tone: 'info' } : null);
  const [shake, setShake] = useState(0);
  const [lockLeft, setLockLeft] = useState(0);

  useEffect(() => {
    if (lockLeft <= 0) return undefined;
    const t = setTimeout(() => setLockLeft((n) => n - 1), 1000);
    return () => clearTimeout(t);
  }, [lockLeft]);

  if (isAuthenticated && signedIn && ROLE_BASE[signedIn.role]) return <Navigate to={homePath(signedIn)} replace />;

  const showError = (err) => {
    const d = err?.details || {};
    setError({ text: err?.message || 'Sign-in failed. Please try again.', attemptsLeft: d.attemptsLeft, code: err?.code });
    if (d.retryAfter) setLockLeft(Number(d.retryAfter));
    setShake((n) => n + 1);
  };

  const finish = ({ user, session }) => {
    setAuth(user, session);
    message.success(`Welcome back, ${user.name}`);
    navigate(homePath(user), { replace: true });
  };

  const handleLogin = async (values) => {
    setLoading(true); setError(null);
    try {
      const res = await authService.login(values);
      if (res.mfaSetup) {
        setSetup(await authService.mfaSetup()); setStep('setup'); setOtp('');
      } else if (res.otpRequired) { setPhone(res.phone || ''); setStep('otp'); setOtp(''); setUseRecovery(false); } else finish(res);
    } catch (err) {
      showError(err);
      form.setFieldValue('password', '');
    } finally { setLoading(false); }
  };

  const handleOtp = async (code) => {
    setLoading(true); setError(null);
    try { finish(await authService.verifyOtp({ otp: code })); } catch (err) {
      showError(err); setOtp('');
      if (err?.code === 'EXPIRED') setStep('credentials');
    } finally { setLoading(false); }
  };

  const handleEnable = async (code) => {
    setLoading(true); setError(null);
    try {
      const res = await authService.mfaEnable({ code });
      setRecovery({ codes: res.recoveryCodes, result: res }); setStep('codes');
    } catch (err) {
      showError(err); setOtp('');
      if (err?.code === 'EXPIRED') setStep('credentials');
    } finally { setLoading(false); }
  };

  const sendReset = async ({ email }) => {
    setLoading(true); setError(null);
    try {
      const r = await accountService.forgotPassword(email);
      setResetEmail(email); setStep('reset');
      setError({ text: r.dev_otp ? `${r.detail} (development mode: code ${r.dev_otp})` : r.detail, tone: 'info' });
    } catch (err) { showError(err); } finally { setLoading(false); }
  };

  const doReset = async ({ code, password }) => {
    setLoading(true); setError(null);
    try {
      await accountService.resetPassword({ email: resetEmail, code, password });
      form.setFieldsValue({ email: resetEmail, password: '' });
      setStep('credentials');
      setError({ text: 'Password changed. Sign in with your new password.', tone: 'success' });
    } catch (err) { showError(err); } finally { setLoading(false); }
  };

  const resend = async () => {
    try { await authService.resendOtp(); message.info('A new code has been sent.'); } catch (err) { showError(err); }
  };

  const maskedPhone = phone ? phone.replace(/(\d{4})-?(\d{3})(\d{4})/, '$1-***$3') : 'your registered phone';
  const locked = lockLeft > 0;

  return (
    <div style={{ minHeight: '100vh', display: 'flex', background: 'var(--bg)' }}>
      {wide && (
        <aside style={{ flex: '1 1 52%', maxWidth: 720, display: 'flex', flexDirection: 'column', justifyContent: 'space-between', padding: '40px 56px', background: 'var(--surface)', borderRight: '1px solid var(--border)' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, fontSize: 13, color: 'var(--muted)', fontWeight: 500 }}>
            <span className="dot" style={{ background: 'var(--primary)' }} /> Administration Portal
          </div>
          <div>
            <img src={logo} alt="IVVSP" style={{ width: 210, height: 'auto', display: 'block', marginBottom: 28, mixBlendMode: 'multiply' }} />
            <h1 style={{ fontSize: 30, lineHeight: 1.25, margin: 0, maxWidth: 520 }}>Intelligent Vehicle Verification &amp; Surveillance Platform</h1>
            <p style={{ color: 'var(--muted)', fontSize: 15, marginTop: 12, maxWidth: 500, lineHeight: 1.6 }}>
              Monitoring, alerting and case management for zone administrators and field officers.
            </p>
            <div style={{ display: 'grid', gap: 18, marginTop: 34, maxWidth: 500 }}>
              {FEATURES.map(([icon, title, sub]) => (
                <div key={title} style={{ display: 'flex', gap: 14 }}>
                  <span className="icon-title" style={{ width: 36, height: 36, fontSize: 16 }}>{icon}</span>
                  <div><div style={{ fontWeight: 600, color: 'var(--text)', fontSize: 14 }}>{title}</div><div className="card-sub" style={{ fontSize: 13 }}>{sub}</div></div>
                </div>
              ))}
            </div>
          </div>
          <div className="card-sub">Authorised personnel only. Every sign-in and action is recorded in the audit log.</div>
        </aside>
      )}

      <main style={{ flex: '1 1 48%', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '32px 20px' }}>
        <div style={{ width: '100%', maxWidth: 400 }}>
          {!wide && <img src={logo} alt="IVVSP" style={{ width: 150, display: 'block', margin: '0 auto 24px', mixBlendMode: 'multiply' }} />}
          <div key={shake} className={`panel ${shake ? 'shake' : ''}`} style={{ padding: '32px 28px', boxShadow: 'var(--shadow-md)' }}>
            {step === 'setup' && setup ? (
              <>
                <span className="icon-title" style={{ width: 40, height: 40, fontSize: 19, marginBottom: 14 }}><SafetyCertificateOutlined /></span>
                <h2 style={{ fontSize: 22, marginBottom: 4 }}>Set up two-factor sign-in</h2>
                <p className="card-sub" style={{ fontSize: 13.5, marginBottom: 16 }}>
                  Your role requires a second step at sign-in. Install an authenticator app (Google Authenticator, Microsoft Authenticator or similar), scan this code, then enter the 6-digit code it shows.
                </p>
                <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 10 }}>
                  <QRCode value={setup.uri} size={176} bordered={false} />
                </div>
                <div style={{ textAlign: 'center', fontSize: 12, color: 'var(--muted)', marginBottom: 16 }}>
                  Can&apos;t scan? Enter this key: <Typography.Text copyable className="mono" style={{ fontSize: 12 }}>{setup.secret}</Typography.Text>
                </div>
                {error && <Alert type="error" showIcon role="alert" title={error.text} style={{ marginBottom: 14 }} />}
                <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 16 }}>
                  <Input.OTP length={6} size="large" value={otp} onChange={(v) => { setOtp(v); if (v.length === 6 && !loading) handleEnable(v); }} onInput={() => error && setError(null)} status={error ? 'error' : ''} />
                </div>
                <Button type="primary" block size="large" loading={loading} disabled={otp.length < 6} onClick={() => handleEnable(otp)} style={{ fontWeight: 600 }}>Turn on and continue</Button>
                <Button type="text" block size="small" onClick={() => { setStep('credentials'); setSetup(null); setError(null); }} style={{ marginTop: 10, color: 'var(--muted)' }}>Cancel</Button>
              </>
            ) : step === 'codes' && recovery ? (
              <>
                <span className="icon-title" style={{ width: 40, height: 40, fontSize: 19, marginBottom: 14 }}><SafetyCertificateOutlined /></span>
                <h2 style={{ fontSize: 22, marginBottom: 4 }}>Save your recovery codes</h2>
                <p className="card-sub" style={{ fontSize: 13.5, marginBottom: 14 }}>
                  If you lose your phone, each of these codes lets you sign in once. Store them somewhere safe, away from your phone. They will not be shown again.
                </p>
                <div className="mono" style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '6px 18px', padding: '14px 18px', background: 'var(--surface-2)', border: '1px solid var(--border)', borderRadius: 8, fontSize: 14, marginBottom: 12 }}>
                  {recovery.codes.map((c) => <span key={c}>{c}</span>)}
                </div>
                <Typography.Text copyable={{ text: recovery.codes.join('\n'), tooltips: ['Copy all', 'Copied'] }} style={{ fontSize: 13 }}>Copy all codes</Typography.Text>
                <Button type="primary" block size="large" onClick={() => finish(recovery.result)} style={{ fontWeight: 600, marginTop: 18 }}>I have saved them, continue</Button>
              </>
            ) : step === 'forgot' || step === 'reset' ? (
              <>
                <Button type="text" size="small" icon={<ArrowLeftOutlined />} onClick={() => { setStep('credentials'); setError(null); }} style={{ marginLeft: -8, marginBottom: 12, color: 'var(--muted)' }}>Back to sign in</Button>
                <h2 style={{ fontSize: 22, marginBottom: 4 }}>Reset your password</h2>
                {error && <Alert type={error.tone || 'error'} showIcon role="alert" title={error.text} style={{ margin: '12px 0 16px' }} />}
                {step === 'forgot' ? (
                  <Form layout="vertical" requiredMark={false} onFinish={sendReset} style={{ marginTop: 14 }}>
                    <p className="card-sub" style={{ fontSize: 13.5 }}>Enter your account email. We will email you a 6-digit code.</p>
                    <Form.Item name="email" label="Email address" rules={[{ required: true, type: 'email', message: 'Enter a valid email' }]}>
                      <Input prefix={<MailOutlined style={{ color: 'var(--subtle)' }} />} size="large" autoComplete="username" />
                    </Form.Item>
                    <Button type="primary" htmlType="submit" block size="large" loading={loading} style={{ fontWeight: 600 }}>Email me a code</Button>
                  </Form>
                ) : (
                  <Form layout="vertical" requiredMark={false} onFinish={doReset}>
                    <Form.Item name="code" label="Code from the email" rules={[{ required: true, pattern: /^\d{6}$/, message: 'Enter the 6-digit code' }]}>
                      <Input size="large" inputMode="numeric" maxLength={6} className="mono" autoComplete="one-time-code" />
                    </Form.Item>
                    <Form.Item name="password" label="New password" rules={[{ required: true, min: 8, message: 'At least 8 characters' }, { pattern: /(?=.*\d)(?=.*[A-Za-z])/, message: 'Use letters and digits' }]}>
                      <Input.Password size="large" autoComplete="new-password" />
                    </Form.Item>
                    <Button type="primary" htmlType="submit" block size="large" loading={loading} style={{ fontWeight: 600 }}>Set new password</Button>
                  </Form>
                )}
              </>
            ) : step === 'credentials' ? (
              <>
                <h2 style={{ fontSize: 22, marginBottom: 4 }}>Sign in</h2>
                <p className="card-sub" style={{ fontSize: 13.5, marginBottom: 22 }}>Use your official account to access the dashboard.</p>

                {error && (
                  <Alert type={error.tone || 'error'} showIcon role="alert" style={{ marginBottom: 18 }}
                    title={locked ? `Too many failed attempts. Try again in ${lockLeft >= 90 ? `${Math.ceil(lockLeft / 60)} minutes` : `${lockLeft}s`}.` : error.text}
                    description={locked ? 'Sign-in is temporarily locked for this account.' : error.code === 'INVALID' && error.attemptsLeft != null && error.attemptsLeft <= 3 ? `${error.attemptsLeft} attempt${error.attemptsLeft === 1 ? '' : 's'} left before a temporary lock.` : undefined} />
                )}

                <Form form={form} onFinish={handleLogin} layout="vertical" requiredMark={false} onValuesChange={() => error && !locked && setError(null)}>
                  <Form.Item name="email" label="Email address" rules={[{ required: true, message: 'Email is required' }, { type: 'email', message: 'Enter a valid email' }]}>
                    <Input prefix={<MailOutlined style={{ color: 'var(--subtle)' }} />} placeholder="name@department.gov.pk" size="large" autoComplete="username" status={error && !error.tone ? 'error' : ''} />
                  </Form.Item>
                  <Form.Item name="password" label="Password" rules={[{ required: true, message: 'Password is required' }]}>
                    <Input.Password prefix={<LockOutlined style={{ color: 'var(--subtle)' }} />} placeholder="Enter your password" size="large" autoComplete="current-password" status={error && !error.tone ? 'error' : ''} />
                  </Form.Item>
                  <Button type="primary" htmlType="submit" block size="large" loading={loading} disabled={locked} style={{ marginTop: 4, fontWeight: 600 }}>
                    {locked ? `Locked (${lockLeft >= 90 ? `${Math.ceil(lockLeft / 60)} min` : `${lockLeft}s`})` : 'Sign in'}
                  </Button>
                </Form>
                {!USE_MOCK_AUTH && (
                  <div style={{ textAlign: 'center', marginTop: 14 }}>
                    <Button type="link" size="small" onClick={() => { setError(null); setStep('forgot'); }}>Forgot password?</Button>
                  </div>
                )}

                {USE_MOCK_AUTH && (
                  <div style={{ marginTop: 22, padding: '12px 14px', borderRadius: 8, background: 'var(--surface-2)', border: '1px solid var(--border)', fontSize: 12.5 }}>
                    <div style={{ fontWeight: 600, color: 'var(--text)', marginBottom: 6 }}>Demo accounts <span className="card-sub" style={{ fontWeight: 400 }}>· password 123456{REQUIRE_OTP ? ` · code ${MOCK_OTP}` : ''}</span></div>
                    <div style={{ display: 'grid', gap: 4 }}>
                      {DEMO_ACCOUNTS.map(([email, role]) => (
                        <button key={email} type="button" onClick={() => form.setFieldsValue({ email, password: '123456' })}
                          style={{ display: 'flex', justifyContent: 'space-between', gap: 8, background: 'none', border: 0, padding: '3px 0', cursor: 'pointer', font: 'inherit', color: 'var(--secondary)', textAlign: 'left' }}>
                          <span className="mono" style={{ fontSize: 12.5 }}>{email}</span><span style={{ color: 'var(--muted)' }}>{role}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <>
                <div><Button type="text" size="small" icon={<ArrowLeftOutlined />} onClick={() => { setStep('credentials'); setError(null); }} style={{ marginLeft: -8, marginBottom: 12, color: 'var(--muted)' }}>Back</Button></div>
                <span className="icon-title" style={{ width: 40, height: 40, fontSize: 19, marginBottom: 14 }}><SafetyCertificateOutlined /></span>
                <h2 style={{ fontSize: 22, marginBottom: 4 }}>Two-step verification</h2>
                <p className="card-sub" style={{ fontSize: 13.5, marginBottom: 22 }}>
                  {USE_MOCK_AUTH ? `Enter the 6-digit code sent to ${maskedPhone}.`
                    : useRecovery ? 'Enter one of the recovery codes you saved when you set up two-factor sign-in. Each code works once.'
                      : 'Open your authenticator app and enter the 6-digit code shown for IVVSP.'}
                </p>
                {error && <Alert type={locked ? 'warning' : 'error'} showIcon role="alert" title={locked ? `Account locked. Try again in ${Math.ceil(lockLeft / 60)} minutes.` : error.text} style={{ marginBottom: 18 }} />}
                {useRecovery ? (
                  <Input size="large" placeholder="XXXXX-XXXXX" value={otp} onChange={(e) => { setOtp(e.target.value.toUpperCase()); if (error) setError(null); }}
                    onPressEnter={() => otp.replace(/[^A-Z0-9]/g, '').length === 10 && handleOtp(otp)} className="mono" autoFocus style={{ marginBottom: 20, textAlign: 'center', letterSpacing: 2 }} />
                ) : (
                  <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 20 }}>
                    <Input.OTP length={6} size="large" value={otp} onChange={(v) => { setOtp(v); if (v.length === 6 && !loading) handleOtp(v); }} onInput={() => error && setError(null)} status={error ? 'error' : ''} autoFocus />
                  </div>
                )}
                <Button type="primary" block size="large" loading={loading} disabled={locked || (useRecovery ? otp.replace(/[^A-Z0-9]/g, '').length !== 10 : otp.length < 6)} onClick={() => handleOtp(otp)} style={{ fontWeight: 600 }}>Verify and continue</Button>
                <div style={{ textAlign: 'center', marginTop: 16, fontSize: 13, color: 'var(--muted)' }}>
                  {USE_MOCK_AUTH ? (<>Didn&apos;t receive it? <Button type="link" size="small" onClick={resend} style={{ padding: 0 }}>Resend code</Button></>)
                    : (<Button type="link" size="small" onClick={() => { setUseRecovery((v) => !v); setOtp(''); setError(null); }} style={{ padding: 0 }}>
                      {useRecovery ? 'Use the authenticator app instead' : 'Lost your phone? Use a recovery code'}</Button>)}
                </div>
                {USE_MOCK_AUTH && <div style={{ textAlign: 'center', marginTop: 6, fontSize: 12.5, color: 'var(--muted)' }}>Demo code: <b className="mono" style={{ color: 'var(--text)' }}>{MOCK_OTP}</b></div>}
              </>
            )}
          </div>
          <div className="card-sub" style={{ textAlign: 'center', marginTop: 18 }}>
            {USE_MOCK_AUTH ? 'Demo mode: data is stored in this browser only.' : 'Protected by two-factor authentication.'}
          </div>
        </div>
      </main>
    </div>
  );
};

export default Login;
