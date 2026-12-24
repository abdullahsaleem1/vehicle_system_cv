import { Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import PrimaryButton from '../../components/common/PrimaryButton';
import { EmptyState, ErrorState, LoadingState } from '../../components/common/States';
import { useMarkNotificationsRead, useNotifications } from '../../hooks/queries';
import { notificationRoute } from '../../services/push';
import { palette, radius, spacing } from '../../constants/colors';
import { formatRelative } from '../../utils/format';
import { t } from '../../i18n';

const ICONS = {
  vehicle_sighting: 'car-search', parked_vehicle_moved: 'car-emergency', vehicle_verification: 'card-account-details-outline', visitor_arrived: 'account-arrow-right',
  sos_accepted: 'shield-check', sos_unanswered: 'phone-alert', sos_closed: 'shield-check-outline',
  membership: 'home-account', report_status: 'file-document-check-outline', complaint_status: 'file-document-check-outline',
};

/** Every message to this citizen (FR-14 and report updates). It works without phone notifications. */
export default function NotificationsScreen() {
  const router = useRouter();
  const inbox = useNotifications();
  const markRead = useMarkNotificationsRead();
  const items = inbox.data ?? [];

  const open = (item) => {
    if (!item.read) markRead.mutate(item.id);
    const route = notificationRoute(item);
    if (route) router.navigate(route);
  };

  return (
    <Screen scroll onRefresh={inbox.refetch} refreshing={inbox.isRefetching}>
      {inbox.isPending ? <LoadingState label="Loading notifications…" /> : null}
      {inbox.isError ? <ErrorState error={inbox.error} onRetry={inbox.refetch} retrying={inbox.isFetching} /> : null}
      {inbox.isSuccess && !items.length ? (
        <EmptyState icon="bell-outline" title="No notifications" message="Updates about your vehicles, visitors and reports appear here." />
      ) : null}
      {items.some((n) => !n.read) ? (
        <PrimaryButton label="Mark all as read" mode="text" compact loading={markRead.isPending} onPress={() => markRead.mutate(null)} testID="notifications-read-all" />
      ) : null}
      {items.map((item) => (
        <Pressable key={item.id} onPress={() => open(item)} accessibilityRole="button"
          accessibilityLabel={`${item.read ? '' : t('Unread. ')}${t(item.title)}. ${t(item.body)}`}
          style={[styles.row, !item.read && styles.unread]}>
          <Icon source={ICONS[item.kind] ?? 'bell-outline'} size={22} color={item.read ? palette.slate500 : palette.blue600} />
          <View style={styles.text}>
            <Text style={[styles.title, !item.read && styles.titleUnread]}>{item.title}</Text>
            <Text style={styles.body}>{item.body}</Text>
            <Text style={styles.time}>{formatRelative(item.createdAt)}</Text>
          </View>
        </Pressable>
      ))}
    </Screen>
  );
}

const styles = StyleSheet.create({
  row: {
    flexDirection: 'row', gap: spacing.md, padding: spacing.md, marginBottom: spacing.sm, borderRadius: radius.md,
    borderWidth: 1, borderColor: palette.slate200, backgroundColor: palette.white,
  },
  unread: { backgroundColor: palette.blue50, borderColor: palette.blue600 },
  text: { flex: 1 },
  title: { fontSize: 15, color: palette.slate900 },
  titleUnread: { fontWeight: '700' },
  body: { fontSize: 13, color: palette.slate700, marginTop: 2 },
  time: { fontSize: 12, color: palette.slate500, marginTop: 4 },
});
