import { useState } from 'react';
import { Menu, Layout, Tooltip, Grid, Drawer } from 'antd';
import { LogoutOutlined, MenuFoldOutlined, MenuUnfoldOutlined } from '@ant-design/icons';
import { useNavigate, useLocation } from 'react-router-dom';
import sidebarLogo from '../../assets/sidebar-logo.png';
import useAuthStore from '../../store/authStore';
import useUiStore from '../../store/uiStore';
import { useSignOut } from '../../services/authService';
import { getMenu, getMenuGroups, matchMenu, ROLE_LABEL } from './menuConfig';

const { Sider } = Layout;

const Brand = ({ collapsed }) => (
  <div style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
    <img src={sidebarLogo} alt="" style={{ height: 28, width: 'auto', flex: 'none' }} />
    {!collapsed && (
      <div style={{ lineHeight: 1.15, minWidth: 0 }}>
        <div style={{ fontSize: 16, fontWeight: 700, color: 'var(--text)', letterSpacing: 0.4 }}>IVVSP</div>
        <div style={{ fontSize: 11.5, color: 'var(--muted)', whiteSpace: 'nowrap' }}>Admin Console</div>
      </div>
    )}
  </div>
);

const NavBody = ({ collapsed, onNavigate, onToggle, showToggle }) => {
  const user = useAuthStore((s) => s.user);
  const navigate = useNavigate();
  const location = useLocation();
  const signOut = useSignOut();
  const selected = matchMenu(getMenu(user), location.pathname)?.key;

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <div style={{ height: 64, display: 'flex', alignItems: 'center', justifyContent: collapsed ? 'center' : 'space-between', padding: collapsed ? 0 : '0 14px 0 18px', borderBottom: '1px solid var(--border)', flex: 'none' }}>
        <Brand collapsed={collapsed} />
        {showToggle && !collapsed && (
          <Tooltip title="Collapse sidebar"><button type="button" className="icon-pill" style={{ width: 30, height: 30, border: 0 }} onClick={onToggle} aria-label="Collapse sidebar"><MenuFoldOutlined /></button></Tooltip>
        )}
      </div>
      {showToggle && collapsed && (
        <Tooltip title="Expand sidebar" placement="right">
          <button type="button" className="icon-pill" style={{ width: 36, height: 32, border: 0, margin: '10px auto 0' }} onClick={onToggle} aria-label="Expand sidebar"><MenuUnfoldOutlined /></button>
        </Tooltip>
      )}

      <nav style={{ flex: 1, overflowY: 'auto', overflowX: 'hidden', padding: collapsed ? '4px 8px' : '4px 12px' }} aria-label="Main navigation">
        <Menu
          className="side-menu"
          mode="inline"
          inlineCollapsed={collapsed}
          selectedKeys={selected ? [selected] : []}
          items={getMenuGroups(user)}
          onClick={({ key }) => { navigate(key); onNavigate?.(); }}
        />
      </nav>

      <div style={{ borderTop: '1px solid var(--border)', padding: collapsed ? '10px 8px' : '12px', flex: 'none' }}>
        {!collapsed && (
          <div style={{ display: 'flex', alignItems: 'center', gap: 10, padding: '4px 4px 10px' }}>
            <span className="icon-title" style={{ width: 34, height: 34, borderRadius: '50%', fontWeight: 600, fontSize: 13 }}>{(user?.name || '?').split(' ').map((p) => p[0]).slice(0, 2).join('')}</span>
            <div style={{ minWidth: 0, lineHeight: 1.3 }}>
              <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{user?.name}</div>
              <div style={{ fontSize: 12, color: 'var(--muted)' }}>{ROLE_LABEL[user?.role]}</div>
            </div>
          </div>
        )}
        <Tooltip title={collapsed ? 'Sign out' : ''} placement="right">
          <button type="button" className="logout-btn" onClick={signOut} style={{ justifyContent: collapsed ? 'center' : 'flex-start' }}>
            <LogoutOutlined />{!collapsed && <span>Sign out</span>}
          </button>
        </Tooltip>
      </div>
    </div>
  );
};

const AppSidebar = () => {
  const [collapsed, setCollapsed] = useState(false);
  const screens = Grid.useBreakpoint();
  const mobile = screens.lg === false; // below 992px the sidebar becomes a slide-in drawer
  const { navOpen, setNavOpen } = useUiStore();

  if (mobile) {
    return (
      <Drawer open={navOpen} onClose={() => setNavOpen(false)} placement="left" size={272} closable={false}
        styles={{ body: { padding: 0 }, header: { display: 'none' } }}>
        <NavBody collapsed={false} onNavigate={() => setNavOpen(false)} />
      </Drawer>
    );
  }
  return (
    <Sider className="app-sider" trigger={null} collapsible collapsed={collapsed} width={256} collapsedWidth={72}
      style={{ position: 'sticky', top: 0, height: '100vh', overflow: 'hidden' }}>
      <NavBody collapsed={collapsed} showToggle onToggle={() => setCollapsed((c) => !c)} />
    </Sider>
  );
};

export default AppSidebar;
