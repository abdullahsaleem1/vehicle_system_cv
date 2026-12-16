import { Result, Button } from 'antd';
import { useNavigate } from 'react-router-dom';
import useAuthStore from '../store/authStore';
import { ROLE_BASE } from '../data/constants';

const NotFound = () => {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  return (
    <div className="panel" style={{ padding: '32px 24px', marginTop: 8 }}>
      <Result status="404" title="Page not found" subTitle="The page you requested does not exist in this workspace."
        extra={<Button type="primary" onClick={() => navigate(`${ROLE_BASE[user?.role] || ''}/dashboard`)}>Back to dashboard</Button>} />
    </div>
  );
};
export default NotFound;
