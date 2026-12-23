import { lazy, Suspense } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { Spin } from 'antd';
import Login from '../pages/auth/Login';
import ProtectedRoute from '../components/common/ProtectedRoute';
import ModuleGate from '../components/common/ModuleGate';
import AppLayout from '../components/layout/AppLayout';
import { homePath } from '../components/layout/menuConfig';
import useAuthStore from '../store/authStore';
import { USE_MOCK_DATA } from '../config';
import { ROLE_BASE } from '../data/constants';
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
const VehicleTracking = lazy(() => (USE_MOCK_DATA ? import('../pages/tracking/VehicleTracking') : import('../pages/tracking/TrackVehicle')));
const Incidents = lazy(() => import('../pages/incidents/Incidents'));
const IncidentDetail = lazy(() => import('../pages/incidents/IncidentDetail'));
const Zones = lazy(() => import('../pages/zones/Zones'));
const AuditLogs = lazy(() => import('../pages/audit/AuditLogs'));
const Privacy = lazy(() => import('../pages/privacy/Privacy'));
const Users = lazy(() => import('../pages/users/Users'));
const GateLog = lazy(() => import('../pages/gates/GateLog'));
const Passes = lazy(() => import('../pages/gates/Passes'));
const Residents = lazy(() => import('../pages/gates/Residents'));
const Gates = lazy(() => import('../pages/gates/Gates'));
const Roles = lazy(() => import('../pages/users/Roles'));
const Patrol = lazy(() => import('../pages/patrol/Patrol'));
const RoadSafety = lazy(() => import('../pages/safety/RoadSafety'));
const Webhooks = lazy(() => import('../pages/webhooks/Webhooks'));
const Contacts = lazy(() => import('../pages/contacts/Contacts'));
const Readiness = lazy(() => import('../pages/readiness/Readiness'));
const Help = lazy(() => import('../pages/help/Help'));

const PAGES = [
  ['live-monitor', 'live-monitor', LiveMonitor], ['alerts', 'alerts', Alerts], ['cases', 'cases', Cases], ['cases/:caseId', 'cases', CaseDetail],
  ['reports', 'reports', Reports], ['watchlist', 'watchlist', Watchlist], ['vehicle-tracking', 'vehicle-tracking', VehicleTracking],
  ['incidents', 'incidents', Incidents], ['incidents/:incidentId', 'incidents', IncidentDetail],
  ['zones', 'zones', Zones], ['audit-logs', 'audit-logs', AuditLogs], ['privacy', 'privacy', Privacy], ['users', 'users', Users], ['help', 'help', Help],
  ['gate-log', 'gate-log', GateLog], ['passes', 'passes', Passes], ['residents', 'residents', Residents], ['gates', 'gates', Gates], ['roles', 'roles', Roles],
  ['road-safety', 'road-safety', RoadSafety], ['patrol', 'patrol', Patrol], ['webhooks', 'webhooks', Webhooks], ['contacts', 'contacts', Contacts],
  ['security-report', 'readiness', Readiness],
];

const Home = () => <Navigate to={homePath(useAuthStore((s) => s.user))} replace />;

const DASHBOARDS = { super_admin: SuperAdminDashboard, officer: OfficerDashboard }; // others: the zone dashboard

const RoleShell = ({ role, Dashboard }) => (
  <ProtectedRoute allowedRoles={[role]}>
    <AppLayout>
      <Suspense fallback={<div style={{ display: 'grid', placeItems: 'center', height: 320 }}><Spin size="large" /></div>}>
        <Routes>
          <Route index element={<Home />} />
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
      {Object.entries(ROLE_BASE).map(([role, base]) => (
        <Route key={role} path={`${base}/*`} element={<RoleShell role={role} Dashboard={DASHBOARDS[role] || ZoneAdminDashboard} />} />
      ))}
      <Route path="/" element={<Navigate to="/login" replace />} />
      <Route path="*" element={<Navigate to="/login" replace />} />
    </Routes>
  </BrowserRouter>
);

export default AppRouter;
