// What the signed-in user may do. The server decides and enforces it; these helpers only choose what to show.
import { USE_MOCK_DATA } from '../config';

const DEMO_MANAGER = ['super_admin', 'zone_admin'];

// API mode: the permission list that came with the sign-in. Demo mode has only its three original roles.
export const can = (user, permission) => (USE_MOCK_DATA ? DEMO_MANAGER.includes(user?.role) : !!user?.can?.includes(permission));

// Whether a record's zone is one the user works in (zoneIds is null for the platform owner: every zone)
export const inReach = (user, zoneId) => {
  if (USE_MOCK_DATA) return user?.role === 'super_admin' || zoneId === user?.zoneId;
  return !user?.zoneIds || user.zoneIds.includes(String(zoneId));
};

export const worksIn = (staff, zoneId) => (staff.zoneIds?.length ? staff.zoneIds.includes(zoneId) : staff.zoneId === zoneId);
