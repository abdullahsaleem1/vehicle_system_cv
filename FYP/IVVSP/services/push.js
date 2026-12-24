import { Platform } from 'react-native';
import Constants, { ExecutionEnvironment } from 'expo-constants';

import { endpoints } from './api';
import { t } from '../i18n';

/**
 * Phone notifications through Expo's push service (FR-04, FR-14).
 *
 * They need an installed build with an EAS project id and, on Android, Firebase credentials: see
 * docs/api/INTEGRATION.md. Expo Go on Android cannot receive them, and importing the module there logs an error,
 * so it is loaded only where it works. Everywhere else the in-app inbox still shows every message.
 */
const projectId = Constants.expoConfig?.extra?.eas?.projectId ?? Constants.easConfig?.projectId;
const inExpoGo = Constants.executionEnvironment === ExecutionEnvironment.StoreClient;
export const pushSupported = Platform.OS !== 'web' && !inExpoGo && Boolean(projectId);

const load = () => require('expo-notifications');

/** The screen a notification is about, or null. Used by the inbox and by a tap on a phone notification. */
export function notificationRoute({ kind, refType, ref_type: snake } = {}) {
  const ref = refType ?? snake;
  if (kind === 'vehicle_sighting' || kind === 'vehicle_verification' || kind === 'parked_vehicle_moved') return '/(tabs)/vehicles';
  if (ref === 'sos') return '/(modal)/sos';
  if (kind === 'membership' || kind === 'visitor_arrived') return '/(tabs)/visitors';
  if (ref === 'report' || ref === 'complaint') return { pathname: '/(tabs)/report', params: { view: 'tracking' } };
  return null;
}

/** Ask once, register this phone with the API, and open the right screen on a tap. Returns a clean-up function. */
export function startPush(open) {
  if (!pushSupported) return () => {};
  const Notifications = load();
  let stopped = false;
  Notifications.setNotificationHandler({
    handleNotification: async () => ({ shouldShowBanner: true, shouldShowList: true, shouldPlaySound: true, shouldSetBadge: false }),
  });
  const register = async () => {
    try {
      if (Platform.OS === 'android') {     // must exist before Android 13+ will show the permission question
        await Notifications.setNotificationChannelAsync('default', {
          name: t('Vehicle and report updates'), importance: Notifications.AndroidImportance.HIGH,
        });
      }
      let { granted, canAskAgain } = await Notifications.getPermissionsAsync();
      if (!granted && canAskAgain) ({ granted } = await Notifications.requestPermissionsAsync());
      if (!granted || stopped) return;
      const { data } = await Notifications.getExpoPushTokenAsync({ projectId });
      if (!stopped) await endpoints.auth.savePushToken(data);
    } catch (error) {
      if (__DEV__) console.warn('[push] not registered:', error?.message);   // tried again at the next start
    }
  };
  register();
  const handle = (response) => {
    const data = response?.notification?.request?.content?.data;
    if (data) open(notificationRoute(data) ?? '/(modal)/notifications');
    Notifications.clearLastNotificationResponseAsync().catch(() => null);
  };
  Notifications.getLastNotificationResponseAsync().then((r) => { if (r && !stopped) handle(r); }).catch(() => null);  // the tap that started the app
  const subscriptions = [
    Notifications.addNotificationResponseReceivedListener(handle),
    Notifications.addPushTokenListener(register),
  ];
  return () => { stopped = true; subscriptions.forEach((s) => s.remove()); };
}
