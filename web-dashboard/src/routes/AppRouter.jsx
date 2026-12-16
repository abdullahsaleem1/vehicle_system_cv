import { lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import Login from '../pages/auth/Login';
import ProtectedRoute from '../components/common/ProtectedRoute';
import ModuleGate from '../components/common/ModuleGate';
import AppLayout from '../components/layout/AppLayout';
import Unauthorized from '../pages/Unauthorized';
import NotFound from '../pages/NotFound';
import SuperAdminDashboard from '../pages/super-admin/Dashboard';
import ZoneAdminDashboard from '../pages/zone-admin/Dashboard';
import OfficerDashboard from '../pages/officer/Dashboard';

// heavy pages are code-split so the first screen loads quickly (NFR-02)
const LiveMonitor = lazy(() => import('../pages/live/LiveMonitor'));
const Alerts = lazy(() => import('../pages/alerts/Alerts'));
const Cases = lazy(() => import('../pages/cases/Cases'));
const CaseDetail = lazy(() => import('../pages/cases/CaseDetail'));
const Reports = lazy(() => import('../pages/reports/Reports'));
const Watchlist = lazy(() => import('../pages/watchlist/Watchlist'));
const VehicleTracking = lazy(() => import('../pages/tracking/VehicleTracking'));
const Zones = lazy(() => import('../pages/zones/Zones'));
const AuditLogs = lazy(() => import('../pages/audit/AuditLogs'));
const Privacy = lazy(() => import('../pages/privacy/Privacy'));
const Users = lazy(() => import('../pages/users/Users'));
const Help = lazy(() => import('../pages/help/Help'));

const PAGES = [
  ['live-monitor', 'live-monitor', LiveMonitor], ['alerts', 'alerts', Alerts], ['cases', 'cases', Cases], ['cases/:caseId', 'cases', CaseDetail],
  ['reports', 'reports', Reports], ['watchlist', 'watchlist', Watchlist], ['vehicle-tracking', 'vehicle-tracking', VehicleTracking],
  ['zones', 'zones', Zones], ['audit-logs', 'audit-logs', AuditLogs], ['privacy', 'privacy', Privacy], ['users', 'users', Users], ['help', 'help', Help],
];

const RoleShell = ({ role, Dashboard }) => (
  <ProtectedRoute allowedRoles={[role]}>
    <AppLayout>
      <Suspense fallback={<div style={{ display: 'grid', placeItems: 'center', height: 320 }}><Spin size="large" /></div>}>
        <Routes>
          <Route index element={<Navigate to="dashboard" replace />} />
          <Route path="dashboard" element={<ModuleGate module="dashboard"><Dashboard /></ModuleGate>} />
          {PAGES.map(([path, module, Page]) => (
            <Route key={path} path={path} element={<ModuleGate module={module}><Page /></ModuleGate>} />
          ))}
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </AppLayout>
  </ProtectedRoute>
);

const AppRouter = () => (
  <BrowserRouter>
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/unauthorized" element={<Unauthorized />} />
      <Route path="/super-admin/*" element={<RoleShell role="super_admin" Dashboard={SuperAdminDashboard} />} />
      <Route path="/zone-admin/*" element={<RoleShell role="zone_admin" Dashboard={ZoneAdminDashboard} />} />
      <Route path="/officer/*" element={<RoleShell role="officer" Dashboard={OfficerDashboard} />} />
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  </BrowserRouter>
);

export default AppRouter;
