import { Result, Button, Space } from 'antd';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/authStore';
import { ROLE_BASE } from '../data/constants';
import { homePath } from '../components/layout/menuConfig';
import { signOutNow } from '../services/authService';

// Shown when a role or module permission does not allow the requested page (FR-07).
const Unauthorized = () => {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const home = user && ROLE_BASE[user.role] ? homePath(user) : null;
  return (
    <div style={{ minHeight: '100vh', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: 20, background: 'var(--bg)' }}>
      <div className="panel" style={{ padding: '32px 40px', maxWidth: 560, width: '100%' }}>
        <Result status="403" title="Access restricted"
          subTitle="Your role does not have permission to open this page. If you need access, ask the super administrator to update the role permissions."
          extra={(
            <Space wrap style={{ justifyContent: 'center' }}>
              {home && <Button type="primary" onClick={() => navigate(home)}>Go to my start page</Button>}
              <Button onClick={async () => { if (home) await signOutNow(); navigate('/login'); }}>{home ? 'Switch account' : 'Back to sign in'}</Button>
            </Space>
          )} />
      </div>
    </div>
  );
};

export default Unauthorized;
