import { View, StyleSheet } from 'react-native';
import { ActivityIndicator, Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';
import PrimaryButton from './PrimaryButton';
import { palette, spacing } from '../../constants/colors';

/**
 * The three non-happy-path states every data screen needs. Kept as one file so
 * they stay visually consistent — a hand-rolled "something went wrong" per
 * screen is how error UIs drift apart.
 */

/** First-load / pull-to-refresh spinner. */
export function LoadingState({ label = 'Loading…', style }) {
  return (
    <View style={[styles.centered, style]} accessibilityRole="progressbar">
      <ActivityIndicator size="large" color={palette.blue600} />
      <Text style={styles.mutedText}>{label}</Text>
    </View>
  );
}

/** Nothing to show yet (no advisories, no vehicles, no reports). */
export function EmptyState({ icon = 'inbox-outline', title, message, actionLabel, onAction, style }) {
  return (
    <View style={[styles.centered, style]}>
      <Icon source={icon} size={44} color={palette.slate300} />
      <Text style={styles.title}>{title}</Text>
      {message ? <Text style={styles.mutedText}>{message}</Text> : null}
      {actionLabel ? (
        <PrimaryButton label={actionLabel} onPress={onAction} mode="outlined" compact style={styles.action} />
      ) : null}
    </View>
  );
}

/**
 * Request failure with a retry affordance.
 * `error` is the normalised object from `services/api.js`.
 */
export function ErrorState({ error, onRetry, retrying = false, style }) {
  const message =
    error?.message ?? 'We could not reach the IVVSP service. Please try again.';
  const isNetwork = Boolean(error?.isNetworkError);

  return (
    <View style={[styles.centered, style]} accessibilityRole="alert">
      <Icon
        source={isNetwork ? 'wifi-off' : 'alert-circle-outline'}
        size={44}
        color={palette.red600}
      />
      <Text style={styles.title}>Something went wrong</Text>
      <Text style={styles.mutedText}>{message}</Text>
      {onRetry ? (
        <PrimaryButton
          label="Try again"
          onPress={onRetry}
          loading={retrying}
          mode="outlined"
          icon="refresh"
          compact
          style={styles.action}
        />
      ) : null}
    </View>
  );
}

/** Inline banner for form-level (not field-level) errors. */
export function InlineError({ message, style }) {
  if (!message) return null;
  return (
    <View style={[styles.banner, style]} accessibilityRole="alert">
      <Icon source="alert-circle" size={18} color={palette.red600} />
      <Text style={styles.bannerText}>{message}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  centered: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    paddingVertical: spacing.xxl,
    paddingHorizontal: spacing.lg,
    gap: spacing.sm,
  },
  title: {
    fontSize: 16,
    fontWeight: '700',
    color: palette.slate900,
    textAlign: 'center',
  },
  mutedText: {
    fontSize: 14,
    color: palette.slate500,
    textAlign: 'center',
    lineHeight: 20,
  },
  action: { marginTop: spacing.md },
  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.sm,
    backgroundColor: palette.red100,
    borderRadius: 12,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  bannerText: {
    flex: 1,
    fontSize: 13,
    color: palette.red600,
    lineHeight: 18,
  },
});
