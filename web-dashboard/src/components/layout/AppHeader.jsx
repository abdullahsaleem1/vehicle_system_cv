import { useEffect, useState } from 'react';
import { Layout, Dropdown, Badge, Popover, Tooltip, Button, Grid, Breadcrumb, Drawer } from 'antd';
import { LogoutOutlined, DownOutlined, BellOutlined, MenuOutlined, EnvironmentOutlined, UserOutlined, SafetyCertificateOutlined, QuestionCircleOutlined } from '@ant-design/icons';
import { useNavigate, useLocation } from 'react-router-dom';
import useAuthStore from '../../store/authStore';
import useUiStore from '../../store/uiStore';
import { useSignOut } from '../../services/authService';
import { notificationService } from '../../services/dataService';
import { useRealtime } from '../../services/realtime';
import { useNotifications, useNow, useLookups } from '../../hooks/useData';
import { getMenu, homePath, matchMenu, ROLE_LABEL } from './menuConfig';
import { ROLE_BASE } from '../../data/constants';
import { timeAgo } from '../../utils/format';
import { TONES } from '../../theme';
import AccountSecurity from '../common/AccountSecurity';
import Guide from '../common/Guide';
import { USE_MOCK_AUTH } from '../../config';

const { Header } = Layout;
const TYPE_TONE = { alert: 'danger', case: 'primary', report: 'warning', device: 'warning' };

const NotificationPanel = ({ items, user, onOpen, onClose }) => {
  useNow(5000);
  const unread = items.filter((n) => !n.readBy.includes(user.id)).length;
  return (
    <div style={{ width: 'min(360px, calc(100vw - 40px))' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', padding: '2px 4px 10px', borderBottom: '1px solid var(--border)' }}>
        <span className="card-title" style={{ fontSize: 14 }}>Notifications {unread > 0 && <span className="card-sub">· {unread} unread</span>}</span>
        <Button size="small" type="link" disabled={!unread} onClick={() => notificationService.markRead(items.map((n) => n.id), user.id)}>Mark all read</Button>
      </div>
      <div style={{ maxHeight: 380, overflowY: 'auto', marginTop: 6 }}>
        {items.length === 0 && <div className="card-sub" style={{ padding: 20, textAlign: 'center' }}>You are all caught up.</div>}
        {items.slice(0, 25).map((n) => {
          const isUnread = !n.readBy.includes(user.id);
          const [fg, bg] = TONES[TYPE_TONE[n.type] || 'primary'];
          return (
            <div key={n.id} role="button" tabIndex={0} onClick={() => { notificationService.markRead([n.id], user.id); onOpen(n); onClose(); }}
              style={{ display: 'flex', gap: 10, padding: '10px 8px', borderRadius: 8, cursor: 'pointer', background: isUnread ? 'var(--primary-bg)' : 'transparent', marginBottom: 2 }}>
              <span style={{ width: 8, height: 8, borderRadius: '50%', marginTop: 6, flex: 'none', background: isUnread ? fg : 'var(--border-strong)', boxShadow: isUnread ? `0 0 0 3px ${bg}` : 'none' }} />
              <div style={{ minWidth: 0 }}>
                <div style={{ fontSize: 13, color: 'var(--text)', fontWeight: isUnread ? 600 : 500 }}>{n.title}</div>
                <div className="card-sub" style={{ fontSize: 12 }}>{n.body}</div>
                <div style={{ fontSize: 11.5, marginTop: 2, color: 'var(--subtle)' }}>{timeAgo(n.ts)}</div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
};

const AppHeader = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const user = useAuthStore((s) => s.user);
  const notes = useNotifications();
  const { connected, reconnectIn, mode } = useRealtime();
  const { zoneName } = useLookups();
  const [now, setNow] = useState(new Date());
  const [open, setOpen] = useState(false);
  const [security, setSecurity] = useState(false);
  const [guide, setGuide] = useState(false);
  const screens = Grid.useBreakpoint();
  const mobile = screens.lg === false;
  const setNavOpen = useUiStore((st) => st.setNavOpen);
  const signOut = useSignOut();
  const unread = notes.filter((n) => !n.readBy.includes(user.id)).length;

  useEffect(() => {
    const timer = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(timer);
  }, []);

  const base = ROLE_BASE[user.role];
  const page = matchMenu(getMenu(user), location.pathname);
  const sub = location.pathname.split('/')[3]?.replace(/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/, 'Details');
  const crumbs = [
    { title: <a onClick={() => navigate(homePath(user))}>{ROLE_LABEL[user.role]}</a> },
    { title: page ? <a onClick={() => navigate(page.key)}>{page.label}</a> : 'Dashboard' },
    ...(sub ? [{ title: sub }] : []),
  ];
  const livePill = connected
    ? { label: 'Live', color: 'var(--success)', bg: 'var(--success-bg)', border: 'var(--success-border)', dot: 'var(--success)', tip: `Receiving live events (${mode})` }
    : { label: reconnectIn ? `Reconnecting ${reconnectIn}s` : 'Offline', color: 'var(--danger)', bg: 'var(--danger-bg)', border: 'var(--danger-border)', dot: 'var(--danger)', tip: 'Connection lost. Reconnecting automatically.' };

  return (
    <Header className="app-header" style={{ height: 64, padding: mobile ? '0 12px' : '0 24px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12, lineHeight: 'normal' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, minWidth: 0 }}>
        {mobile && <button type="button" className="icon-pill" aria-label="Open navigation" onClick={() => setNavOpen(true)}><MenuOutlined /></button>}
        <Breadcrumb className="hide-xs" items={crumbs} />
        {mobile && <span className="card-title" style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{page?.label || 'Dashboard'}</span>}
      </div>

      <div style={{ display: 'flex', alignItems: 'center', gap: mobile ? 8 : 12, flex: 'none' }}>
        <Tooltip title={livePill.tip}>
          <span className="live-pill" style={{ color: livePill.color, background: livePill.bg, borderColor: livePill.border }}>
            <span className="dot" style={{ background: livePill.dot, animation: connected ? 'pulse 2s infinite' : 'none' }} />
            {livePill.label}
            <span className="hide-sm num" style={{ color: 'var(--muted)', fontWeight: 500 }}>{now.toLocaleTimeString('en-GB')}</span>
          </span>
        </Tooltip>
        <Tooltip title="Help for this page">
          <button type="button" className="icon-pill" aria-label="Help for this page" onClick={() => setGuide(true)}><QuestionCircleOutlined /></button>
        </Tooltip>
        <Popover trigger="click" placement="bottomRight" open={open} onOpenChange={setOpen}
          content={<NotificationPanel items={notes} user={user} onClose={() => setOpen(false)} onOpen={(n) => n.link && navigate(`${base}/${n.link}`)} />}>
          <Badge count={unread} size="small" offset={[-4, 4]}>
            <button type="button" className="icon-pill" aria-label={`Notifications, ${unread} unread`}><BellOutlined /></button>
          </Badge>
        </Popover>

        <Dropdown trigger={['click']} menu={{
          items: [
            { key: 'who', disabled: true, label: <div style={{ lineHeight: 1.4, padding: '2px 0' }}><div style={{ color: 'var(--text)', fontWeight: 600 }}>{user.name}</div><div className="card-sub">{user.email}</div></div> },
            { type: 'divider' },
            { key: 'role', disabled: true, icon: <UserOutlined />, label: ROLE_LABEL[user.role] },
            ...(user.zoneId ? [{ key: 'zone', disabled: true, icon: <EnvironmentOutlined />, label: zoneName(user.zoneId) }] : []),
            { type: 'divider' },
            ...(USE_MOCK_AUTH ? [] : [{ key: 'security', label: 'Account security', icon: <SafetyCertificateOutlined />, onClick: () => setSecurity(true) }]),
            { key: 'logout', label: 'Sign out', icon: <LogoutOutlined />, onClick: signOut, danger: true },
          ],
        }}>
          <button type="button" style={{ display: 'flex', alignItems: 'center', gap: 10, cursor: 'pointer', background: 'none', border: 0, padding: '4px 2px', font: 'inherit' }} aria-label="Account menu">
            <span style={{ width: 36, height: 36, borderRadius: '50%', background: 'var(--primary)', color: '#fff', display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontWeight: 600, fontSize: 13 }}>
              {(user.name || '?').split(' ').map((p) => p[0]).slice(0, 2).join('')}
            </span>
            <span className="hide-sm" style={{ lineHeight: 1.25, textAlign: 'left' }}>
              <span style={{ display: 'block', fontSize: 13.5, fontWeight: 600, color: 'var(--text)' }}>{user.name}</span>
              <span style={{ display: 'block', fontSize: 12, color: 'var(--muted)' }}>{ROLE_LABEL[user.role]}{user.zoneId ? ` · ${zoneName(user.zoneId)}` : ''}</span>
            </span>
            <DownOutlined className="hide-sm" style={{ fontSize: 10, color: 'var(--muted)' }} />
          </button>
        </Dropdown>
        <Drawer title="Help & Guide" open={guide} onClose={() => setGuide(false)} size={520} destroyOnHidden><Guide page={page?.module} /></Drawer>
        {security && <AccountSecurity open onClose={() => setSecurity(false)} />}
      </div>
    </Header>
  );
};

export default AppHeader;
