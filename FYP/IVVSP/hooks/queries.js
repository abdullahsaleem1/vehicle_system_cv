import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { CITIES } from '../constants/colors';
import { endpoints, unwrap } from '../services/api';
import { useAuthStore } from '../store/authStore';

/**
 * Server-state hooks.
 *
 * Every read the app performs goes through here so that cache keys, stale
 * times and invalidation are declared in one place. Spreading `useQuery`
 * calls across screens is how a report list ends up showing a stale count
 * next to a freshly-submitted reference number.
 *
 * Query keys are arrays so that invalidating `['reports', 'mine']` also
 * clears anything derived from it.
 */

export const queryKeys = {
  vehicleStatus: (plate) => ['vehicle-status', plate],
  advisories: (params) => ['advisories', params ?? {}],
  incidentSummary: (params) => ['incident-summary', params ?? {}],
  myReports: () => ['reports', 'mine'],
  myVehicles: () => ['vehicles', 'mine'],
  detections: (params) => ['detections', params ?? {}],
  profile: () => ['profile'],
  notifications: () => ['notifications'],
  zones: () => ['zones'],
  societies: () => ['visitors', 'societies'],
  memberships: () => ['visitors', 'memberships'],
  passes: () => ['visitors', 'passes'],
};

/**
 * FR-10 — plate status lookup.
 *
 * `enabled` is driven by the caller so no request is made until the citizen
 * has actually entered a plate. `staleTime` is deliberately long: registration
 * state changes on the order of days, and re-checking on every tab focus would
 * both waste data and invite the citizen to think nothing is being verified.
 */
export function useVehicleStatus(plate, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.vehicleStatus(plate),
    enabled: Boolean(plate) && enabled,
    staleTime: 5 * 60_000,
    gcTime: 30 * 60_000,
    queryFn: async () => {
      const response = await endpoints.vehicle.status(plate);
      return unwrap(response);
    },
  });
}

/** FR-11 — traffic advisories, optionally filtered by city/zone/severity. */
export function useAdvisories(params, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.advisories(params),
    enabled,
    staleTime: 60_000,
    queryFn: async () => {
      const response = await endpoints.advisories.list(cleanParams(params));
      return unwrap(response);
    },
  });
}

/** FR-11 — incident density summary for the selected zone. */
export function useIncidentSummary(params, { enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.incidentSummary(params),
    enabled,
    staleTime: 60_000,
    queryFn: async () => {
      const response = await endpoints.advisories.incidentSummary(cleanParams(params));
      return unwrap(response);
    },
  });
}

/** FR-12/13/15 — every report the signed-in citizen has filed. */
export function useMyReports({ enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.myReports(),
    enabled,
    staleTime: 30_000,
    queryFn: async () => {
      const response = await endpoints.reports.mine();
      return unwrap(response);
    },
  });
}

/** FR-14 — vehicles registered for monitoring. */
export function useMyVehicles({ enabled = true } = {}) {
  return useQuery({
    queryKey: queryKeys.myVehicles(),
    enabled,
    staleTime: 60_000,
    refetchInterval: 60_000,      // a locked vehicle that moves should not wait for a pull to refresh
    queryFn: async () => {
      const response = await endpoints.vehicles.mine();
      return unwrap(response);
    },
  });
}

/**
 * FR-14 — ANPR detection history for one monitored vehicle.
 *
 * Infinite rather than paginated-by-key on purpose. A plain `useQuery` whose key
 * includes `page` REPLACES the cached page on every increment, so tapping "load
 * older" would drop the sightings already on screen and leave the citizen with
 * a shorter list than before — the opposite of what the button promises. Pages
 * accumulate here instead.
 *
 * `params` must NOT include a `page`; the hook owns paging so that every page
 * shares one cache entry and survives tab switches.
 */
export function useVehicleDetections(params, { enabled = true } = {}) {
  return useInfiniteQuery({
    queryKey: queryKeys.detections(params),
    enabled,
    staleTime: 30_000,
    initialPageParam: 1,
    queryFn: async ({ pageParam }) => {
      const response = await endpoints.vehicles.detections(
        cleanParams({ ...params, page: pageParam }),
      );
      return unwrap(response);
    },
    getNextPageParam: (lastPage) =>
      lastPage?.hasMore ? (Number(lastPage.page) || 1) + 1 : undefined,
  });
}

/** FR-01 — refresh the cached profile from the server. */
export function useProfile({ enabled = true } = {}) {
  const patchUser = useAuthStore((state) => state.patchUser);

  return useQuery({
    queryKey: queryKeys.profile(),
    enabled,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const response = await endpoints.auth.me();
      const user = unwrap(response);
      // Keep the persisted profile in step with the server so a change made
      // on another device shows up here without a full re-login.
      await patchUser(user);
      return user;
    },
  });
}

/**
 * Submission mutations.
 *
 * All three share the same invalidation contract: a successful report changes
 * both the report list and the dashboard counts, so both are invalidated. The
 * mutations never retry — a silently repeated report is worse than a visible
 * failure, because the citizen would have no reference number to quote.
 */
export function useSubmitSuspiciousReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (formData) => endpoints.reports.createSuspicious(formData).then(unwrap),
    onSuccess: () => invalidateCitizenData(client),
  });
}

export function useSubmitLostPlateReport() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (formData) => endpoints.reports.createLostPlate(formData).then(unwrap),
    onSuccess: () => invalidateCitizenData(client),
  });
}

export function useReopenReport() {
  const client = useQueryClient();
  return useMutation({ mutationFn: endpoints.reports.reopen, onSuccess: () => invalidateCitizenData(client) });
}

export function useSubmitComplaint() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (formData) => endpoints.complaints.create(formData).then(unwrap),
    onSuccess: () => invalidateCitizenData(client),
  });
}

export function useAddVehicle() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (formData) => endpoints.vehicles.create(formData).then(unwrap),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['vehicles'] });
      client.invalidateQueries({ queryKey: ['reports'] });
    },
  });
}

/** The parked lock, the nightly lock, and "stolen" or "found" for one vehicle. */
export function useProtectVehicle() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: endpoints.vehicles.protect,
    onSettled: () => {
      client.invalidateQueries({ queryKey: ['vehicles'] });
      client.invalidateQueries({ queryKey: ['reports'] });
    },
  });
}

function invalidateCitizenData(client) {
  client.invalidateQueries({ queryKey: ['reports'] });
  client.invalidateQueries({ queryKey: ['advisories'] });
}

/** Drop keys whose value is `null`/`undefined`/empty so URLs stay clean. */
function cleanParams(params) {
  if (!params) return undefined;
  const entries = Object.entries(params).filter(([, value]) => value !== null && value !== undefined && value !== '');
  return entries.length ? Object.fromEntries(entries) : undefined;
}

/** Messages to this citizen, newest first. Checked every minute while the app is open. */
export function useNotifications() {
  return useQuery({
    queryKey: queryKeys.notifications(),
    staleTime: 15_000,
    refetchInterval: 60_000,
    queryFn: async () => unwrap(await endpoints.notifications.mine()),
  });
}

/** Mark one message read, or all of them with `null`. */
export function useMarkNotificationsRead() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (id) => endpoints.notifications.markRead(id),
    onSettled: () => client.invalidateQueries({ queryKey: queryKeys.notifications() }),
  });
}

/** Zones the server covers in one city, as options for a select. */
export function useZoneOptions(cityCode) {
  const city = CITIES.find((c) => c.code === cityCode)?.label;
  const { data } = useQuery({ queryKey: queryKeys.zones(), staleTime: 10 * 60_000, queryFn: async () => unwrap(await endpoints.zones()) });
  return (data ?? []).filter((z) => city && z.city === city).map((z) => ({ value: z.name, label: z.name }));
}

export function useSocieties() {
  return useQuery({ queryKey: queryKeys.societies(), staleTime: 5 * 60_000, queryFn: async () => unwrap(await endpoints.visitors.societies()) });
}

export function useMemberships() {
  return useQuery({ queryKey: queryKeys.memberships(), queryFn: async () => unwrap(await endpoints.visitors.memberships()) });
}

export function useMyPasses({ enabled = true } = {}) {
  return useQuery({ queryKey: queryKeys.passes(), enabled, queryFn: async () => unwrap(await endpoints.visitors.passes()) });
}

function useVisitorMutation(mutationFn) {
  const client = useQueryClient();
  return useMutation({ mutationFn, onSuccess: () => client.invalidateQueries({ queryKey: ['visitors'] }) });
}
export const useJoinSociety = () => useVisitorMutation(endpoints.visitors.join);
export const useCreatePass = () => useVisitorMutation(endpoints.visitors.createPass);
export const useCancelPass = () => useVisitorMutation(endpoints.visitors.cancelPass);
