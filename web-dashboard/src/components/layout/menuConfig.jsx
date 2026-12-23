/* eslint-disable react-refresh/only-export-components */
import {
  DashboardOutlined, VideoCameraOutlined, AlertOutlined, FileSearchOutlined, UnorderedListOutlined, SettingOutlined,
  AuditOutlined, InboxOutlined, CarOutlined, SafetyOutlined, TeamOutlined, QuestionCircleOutlined, SwapOutlined, IdcardOutlined,
  HomeOutlined, LoginOutlined, LockOutlined, CompassOutlined, ApiOutlined, MailOutlined, EnvironmentOutlined, WarningOutlined, SafetyCertificateOutlined,
} from '@ant-design/icons';
import { ROLE_BASE, ROLE_LABEL } from '../../data/constants';

export { ROLE_LABEL };

// `group` sets the sidebar section. Order here is the order in the sidebar.
const ITEMS = [
  { module: 'dashboard', group: 'Overview', path: 'dashboard', icon: <DashboardOutlined />, label: 'Dashboard' },
  { module: 'live-monitor', group: 'Overview', path: 'live-monitor', icon: <VideoCameraOutlined />, label: 'Live Monitor' },
  { module: 'alerts', group: 'Operations', path: 'alerts', icon: <AlertOutlined />, label: 'Alerts' },
  { module: 'incidents', group: 'Operations', path: 'incidents', icon: <EnvironmentOutlined />, label: 'Incidents' },
  { module: 'road-safety', group: 'Operations', path: 'road-safety', icon: <WarningOutlined />, label: 'Road Safety' },
  { module: 'patrol', group: 'Operations', path: 'patrol', icon: <CompassOutlined />, label: 'Patrol' },
  { module: 'reports', group: 'Operations', path: 'reports', icon: <InboxOutlined />, label: 'Citizen Reports' },
  { module: 'watchlist', group: 'Operations', path: 'watchlist', icon: <UnorderedListOutlined />, label: 'Watchlist' },
  { module: 'vehicle-tracking', group: 'Operations', path: 'vehicle-tracking', icon: <CarOutlined />, label: 'Vehicle Tracking' },
  { module: 'gate-log', group: 'Gates', path: 'gate-log', icon: <SwapOutlined />, label: 'Gate Log' },
  { module: 'passes', group: 'Gates', path: 'passes', icon: <IdcardOutlined />, label: 'Visitor Passes' },
  { module: 'residents', group: 'Gates', path: 'residents', icon: <HomeOutlined />, label: 'Residents' },
  { module: 'cases', group: 'Investigations', path: 'cases', icon: <FileSearchOutlined />, label: 'Cases', officerLabel: 'My Cases' },
  { module: 'readiness', group: 'Administration', path: 'security-report', icon: <SafetyCertificateOutlined />, label: 'Security Report' },
  { module: 'zones', group: 'Administration', path: 'zones', icon: <SettingOutlined />, label: 'Zones & Devices' },
  { module: 'gates', group: 'Administration', path: 'gates', icon: <LoginOutlined />, label: 'Societies & Gates' },
  { module: 'users', group: 'Administration', path: 'users', icon: <TeamOutlined />, label: 'User Management' },
  { module: 'roles', group: 'Administration', path: 'roles', icon: <LockOutlined />, label: 'Role Permissions' },
  { module: 'contacts', group: 'Administration', path: 'contacts', icon: <MailOutlined />, label: 'Contact Requests' },
  { module: 'webhooks', group: 'Administration', path: 'webhooks', icon: <ApiOutlined />, label: 'Webhooks' },
  { module: 'audit-logs', group: 'Administration', path: 'audit-logs', icon: <AuditOutlined />, label: 'Audit Logs' },
  { module: 'privacy', group: 'Administration', path: 'privacy', icon: <SafetyOutlined />, label: 'Privacy & Compliance' },
  { module: 'help', group: 'Support', path: 'help', icon: <QuestionCircleOutlined />, label: 'Help & Guide' },
];

// Flat list of the modules the signed-in user may open (permissions come from the login response / Privacy matrix).
export const getMenu = (user) => {
  if (!user) return [];
  const base = ROLE_BASE[user.role];
  return ITEMS
    .filter((i) => user.permissions?.[i.module])
    .map((i) => ({ key: `${base}/${i.path}`, module: i.module, icon: i.icon, group: i.group, label: user.role === 'officer' && i.officerLabel ? i.officerLabel : i.label }));
};

// Where a user lands: the dashboard, or for roles without one the first page they may open
export const homePath = (user) => getMenu(user)[0]?.key || '/unauthorized';

// Same items grouped into sidebar sections (antd Menu "group" items).
export const getMenuGroups = (user) => {
  const flat = getMenu(user);
  const groups = [];
  // eslint-disable-next-line no-unused-vars -- `module` is ours, and the menu would put it on the page
  flat.forEach(({ group, module, ...item }) => {
    let g = groups.find((x) => x.label === group);
    if (!g) { g = { type: 'group', key: `g-${group}`, label: group, children: [] }; groups.push(g); }
    g.children.push(item);
  });
  return groups;
};

export const matchMenu = (menu, pathname) =>
  [...menu].sort((a, b) => b.key.length - a.key.length).find((m) => pathname === m.key || pathname.startsWith(`${m.key}/`));
