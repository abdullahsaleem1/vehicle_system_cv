import { useEffect, useState } from 'react';
import { Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import useAuthStore from '../../store/authStore';
import { authService, signOutNow } from '../../services/authService';

// Role gate for a whole workspace (/super-admin, /zone-admin, /officer). With a real backend the stored profile is only a
// hint: the session is confirmed with the server once per tab before anything renders. The backend must still enforce
// every permission on every request.
const ProtectedRoute = ({ children, allowedRoles }) => {
  const { isAuthenticated, user, verified } = useAuthStore();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!isAuthenticated || verified) return;
    authService.restoreSession().catch(() => { signOutNow({ callServer: false }); setFailed(true); });
  }, [isAuthenticated, verified]);

  if (!isAuthenticated || failed) return <Navigate to="/login" replace />;
  if (!verified) return <div style={{ display: 'grid', placeItems: 'center', height: '100vh' }}><Spin size="large" description="Restoring your session" /></div>;
  if (allowedRoles && !allowedRoles.includes(user?.role)) return <Navigate to="/unauthorized" replace />;
  return children;
};

export default ProtectedRoute;
