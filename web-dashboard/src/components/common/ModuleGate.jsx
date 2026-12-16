import { Navigate } from 'react-router-dom';
import useAuthStore from '../../store/authStore';

// Route-level check against the per-module permissions (FR-07). Wrong role / revoked module -> 403 page.
const ModuleGate = ({ module, children }) => {
  const user = useAuthStore((s) => s.user);
  if (!user?.permissions?.[module]) return <Navigate to="/unauthorized" replace />;
  return children;
};
export default ModuleGate;
