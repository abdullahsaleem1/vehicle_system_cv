/* eslint-disable react-refresh/only-export-components */
import {
  DashboardOutlined, VideoCameraOutlined, AlertOutlined, FileSearchOutlined, UnorderedListOutlined, SettingOutlined,
  AuditOutlined, InboxOutlined, CarOutlined, SafetyOutlined, TeamOutlined, QuestionCircleOutlined,
} from '@ant-design/icons';
import { ROLE_BASE, ROLE_LABEL } from '../../data/constants';

export { ROLE_LABEL };

// `group` sets the sidebar section. Order here is the order in the sidebar.
const ITEMS = [
  { module: 'dashboard', group: 'Overview', path: 'dashboard', icon: <DashboardOutlined />, label: 'Dashboard' },
  { module: 'live-monitor', group: 'Overview', path: 'live-monitor', icon: <VideoCameraOutlined />, label: 'Live Monitor' },
  { module: 'alerts', group: 'Operations', path: 'alerts', icon: <AlertOutlined />, label: 'Alerts' },
  { module: 'reports', group: 'Operations', path: 'reports', icon: <InboxOutlined />, label: 'Citizen Reports' },
  { module: 'watchlist', group: 'Operations', path: 'watchlist', icon: <UnorderedListOutlined />, label: 'Watchlist' },
  { module: 'vehicle-tracking', group: 'Operations', path: 'vehicle-tracking', icon: <CarOutlined />, label: 'Vehicle Tracking' },
  { module: 'cases', group: 'Investigations', path: 'cases', icon: <FileSearchOutlined />, label: 'Cases', officerLabel: 'My Cases' },
  { module: 'zones', group: 'Administration', path: 'zones', icon: <SettingOutlined />, label: 'Zones & Devices' },
  { module: 'users', group: 'Administration', path: 'users', icon: <TeamOutlined />, label: 'User Management' },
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
    .map((i) => ({ key: `${base}/${i.path}`, icon: i.icon, group: i.group, label: user.role === 'officer' && i.officerLabel ? i.officerLabel : i.label }));
};

// Same items grouped into sidebar sections (antd Menu "group" items).
export const getMenuGroups = (user) => {
  const flat = getMenu(user);
  const groups = [];
  flat.forEach(({ group, ...item }) => {
    let g = groups.find((x) => x.label === group);
    if (!g) { g = { type: 'group', key: `g-${group}`, label: group, children: [] }; groups.push(g); }
    g.children.push(item);
  });
  return groups;
};

export const matchMenu = (menu, pathname) =>
  [...menu].sort((a, b) => b.key.length - a.key.length).find((m) => pathname === m.key || pathname.startsWith(`${m.key}/`));
