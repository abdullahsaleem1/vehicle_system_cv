import { StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';
import { VEHICLE_STATUS_META, WORKFLOW_STATUS_META, SEVERITY_META } from '../../constants/colors';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Colour-coded status badge (FR-10, NFR-04).
 *
 * Accessibility rule: a badge NEVER encodes meaning in colour alone. Each
 * variant renders an icon glyph *and* a text label, so the indicator is still
 * legible to a colour-blind citizen, in greyscale, and to a screen reader
 * (the glyph is marked decorative and the label carries the meaning).
 */

const VEHICLE_VARIANTS = {
  REGISTERED: {
    icon: 'shield-check',
    label: 'Registered',
    color: VEHICLE_STATUS_META.REGISTERED.color,
    background: VEHICLE_STATUS_META.REGISTERED.surface,
  },
  UNREGISTERED: {
    icon: 'alert-circle',
    label: 'Unregistered',
    color: VEHICLE_STATUS_META.UNREGISTERED.color,
    background: VEHICLE_STATUS_META.UNREGISTERED.surface,
  },
  STOLEN: {
    icon: 'shield-alert',
    label: 'Stolen',
    color: VEHICLE_STATUS_META.STOLEN.color,
    background: VEHICLE_STATUS_META.STOLEN.surface,
  },
};

const WORKFLOW_VARIANTS = {
  SUBMITTED: { label: 'Submitted', ...pick(WORKFLOW_STATUS_META.SUBMITTED) },
  UNDER_REVIEW: { label: 'Under Review', ...pick(WORKFLOW_STATUS_META.UNDER_REVIEW) },
  RESOLVED: { label: 'Resolved', ...pick(WORKFLOW_STATUS_META.RESOLVED) },
  REJECTED: { label: 'Closed', ...pick(WORKFLOW_STATUS_META.REJECTED) },
};

const SEVERITY_VARIANTS = {
  LOW: { label: 'Low', icon: 'information', ...pick(SEVERITY_META.LOW) },
  MEDIUM: { label: 'Medium', icon: 'alert', ...pick(SEVERITY_META.MEDIUM) },
  HIGH: { label: 'High', icon: 'alert-circle', ...pick(SEVERITY_META.HIGH) },
  CRITICAL: { label: 'Critical', icon: 'alert-octagon', ...pick(SEVERITY_META.CRITICAL) },
};

function pick(meta) {
  return { color: meta.color, background: meta.surface };
}

const VARIANT_SETS = {
  vehicle: VEHICLE_VARIANTS,
  workflow: WORKFLOW_VARIANTS,
  severity: SEVERITY_VARIANTS,
};

export default function StatusBadge({
  variant = 'vehicle',
  status,
  size = 'medium',
  style,
  /** Override the derived label text (e.g. show the raw enum). */
  label,
}) {
  const set = VARIANT_SETS[variant];
  const config = set?.[status];

  // Never render an unknown status as a silent blank — surface it so a backend
  // enum change is visible during QA rather than hidden.
  if (!config) {
    if (__DEV__) console.warn(`[StatusBadge] Unknown ${variant} status:`, status);
    return (
      <View style={[styles.badge, styles.unknown, style]}>
        <Text style={styles.unknownText} numberOfLines={1}>
          {status ?? 'Unknown'}
        </Text>
      </View>
    );
  }

  const small = size === 'small';
  const text = label ?? config.label;
  const iconSize = small ? 13 : 15;
  const fontSize = small ? 11 : 13;

  return (
    <View
      style={[styles.badge, { backgroundColor: config.background }, style]}
      accessibilityRole="text"
      accessibilityLabel={t('Status: {status}', { status: t(text) })}
    >
      <View style={styles.row}>
        {config.icon ? (
          <Icon
            source={config.icon}
            size={iconSize}
            color={config.color}
          />
        ) : (
          // Workflow/severity variants without a glyph still need a non-colour
          // differentiator; a filled dot is enough given the text label.
          <View style={[styles.dot, { backgroundColor: config.color }]} />
        )}
        <Text style={[styles.label, { color: config.color, fontSize }]} numberOfLines={1}>
          {text}
        </Text>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: {
    alignSelf: 'flex-start',
    borderRadius: radius.sm,
    paddingHorizontal: spacing.md,
    paddingVertical: 6,
  },
  row: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  dot: { width: 8, height: 8, borderRadius: 4 },
  label: { fontWeight: '700', letterSpacing: 0.2 },
  unknown: { backgroundColor: palette.slate100 },
  unknownText: { color: palette.slate500, fontSize: 12, fontWeight: '600' },
});
