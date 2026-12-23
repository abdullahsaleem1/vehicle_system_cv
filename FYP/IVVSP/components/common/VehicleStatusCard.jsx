import { StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import { VEHICLE_STATUS_META, palette, radius, spacing } from '../../constants/colors';
import { formatDateTime } from '../../utils/format';
import PrimaryButton from './PrimaryButton';
import { dialNumber } from './EmergencyCallout';
import { t } from '../../i18n';

/**
 * Vehicle status result (FR-10).
 *
 * The whole point of this component is that a citizen can tell what happened
 * to a plate in under a second, in bright sunlight, and without relying on
 * colour perception. Three things carry the meaning redundantly:
 *
 *   1. a large glyph      (`shield-check` / `alert-circle` / `shield-alert`)
 *   2. a plain-text label ("Clear", "Unregistered", "Stolen")
 *   3. a colour
 *
 * Drop any one of those and it still reads. That is the NFR-04 requirement
 * expressed as a layout decision rather than a note in a design doc.
 *
 * The layout follows the IVVSP check-vehicle design: a tinted status banner
 * (colour = status) with the glyph standing directly on the tint, a plain
 * detail list underneath, and a tinted footnote callout that states the
 * consequence in one sentence.
 *
 * For a STOLEN result the footnote is replaced by the two actions that
 * matter — do not approach the vehicle, and call the helpline — because that
 * is the moment the citizen most needs to be told what to do, not just what
 * we found.
 */
export default function VehicleStatusCard({ status, plate, details, checkedAt, compact = false }) {
  const meta = VEHICLE_STATUS_META[status] ?? VEHICLE_STATUS_META.UNREGISTERED;
  const isStolen = status === 'STOLEN';
  // A clear plate is the only result that gets the "verified" tick beside the
  // registration record — the tick means "this plate checks out", which is
  // exactly what the record underneath it says.
  const verified = status === 'REGISTERED';

  return (
    <View style={styles.wrap} accessibilityRole="summary"
      accessibilityLabel={`${plate ?? ''} ${t('Status: {status}', { status: t(meta.statusText) })}. ${t(meta.description)}`}
    >
      {/* --- Status banner ------------------------------------------------ */}
      <View style={[styles.banner, { backgroundColor: meta.surface }]}>
        <Icon source={meta.icon} size={30} color={meta.color} />
        <View style={styles.bannerText}>
          <Text style={[styles.statusLine, { color: meta.text }]} numberOfLines={2}>
            {t('Status: {status}', { status: t(meta.statusText) })}
          </Text>
          <Text style={[styles.description, { color: meta.subText }]}>{meta.description}</Text>
        </View>
      </View>

      {details || (!compact && plate) ? (
        <DetailList
          plate={compact ? null : plate}
          details={details}
          verified={verified && !compact}
        />
      ) : null}

      {isStolen && !compact ? (
        <StolenGuidance />
      ) : !compact && meta.footnote ? (
        <View style={[styles.footnote, { backgroundColor: meta.surface }]}>
          <Icon source="shield" size={24} color={meta.color} />
          <Text style={[styles.footnoteText, { color: meta.subText }]}>{meta.footnote}</Text>
        </View>
      ) : null}

      {/* The registry is invented data, so a result must never look like an official one. */}
      <Text style={styles.timestamp}>Demo registry data, not an official record</Text>
      {checkedAt && compact ? (
        <Text style={styles.timestamp}>{t('Last checked {when}', { when: formatDateTime(checkedAt) })}</Text>
      ) : null}
    </View>
  );
}

function DetailList({ plate, details, verified }) {
  const entries = [];

  if (plate) {
    entries.push(['License Plate', plate]);
  }

  Object.entries(details ?? {}).forEach(([label, value]) => {
    if (value !== null && value !== undefined && value !== '') {
      entries.push([label, value]);
    }
  });

  if (!entries.length) return null;

  const rows = entries.map(([label, value]) => (
    <View key={label} style={styles.detailRow}>
      <Text style={styles.detailLabel}>{label}</Text>
      <Text style={styles.detailValue} numberOfLines={2}>
        {String(value)}
      </Text>
    </View>
  ));

  if (!verified) {
    return <View style={styles.details}>{rows}</View>;
  }

  return (
    <View style={styles.detailsRow}>
      <View style={styles.verifiedIcon}>
        <Icon source="check-circle" size={28} color={palette.blue600} />
      </View>
      <View style={styles.details}>{rows}</View>
    </View>
  );
}

function StolenGuidance() {
  return (
    <View style={styles.guidance}>
      <View style={styles.guidanceRow}>
        <Icon source="alert-octagon" size={18} color={palette.red600} />
        <Text style={styles.guidanceText}>
          Do not confront or approach the vehicle. Note the location and move to safety.
        </Text>
      </View>
      <View style={styles.guidanceRow}>
        <Icon source="phone" size={18} color={palette.red600} />
        <Text style={styles.guidanceText}>
          Report the sighting to the police on 15 right away.
        </Text>
      </View>
      <PrimaryButton
        label="Call police 15"
        icon="phone"
        tone="danger"
        compact
        onPress={() => dialNumber('15')}
        style={styles.guidanceCall}
        testID="stolen-call-15"
      />
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: spacing.md },

  banner: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
    borderRadius: radius.lg,
    padding: spacing.lg,
  },
  bannerText: { flex: 1, gap: 2 },
  statusLine: { fontSize: 17, fontWeight: '800' },
  description: {
    fontSize: 13,
    lineHeight: 19,
    fontWeight: '500',
  },

  detailsRow: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.md,
  },
  verifiedIcon: { paddingTop: 2 },
  details: {
    flex: 1,
    gap: spacing.xs,
  },
  detailRow: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'flex-start',
    gap: spacing.md,
    paddingVertical: spacing.xs,
  },
  detailLabel: { fontSize: 13, color: palette.slate500, flexShrink: 0 },
  detailValue: {
    fontSize: 13,
    fontWeight: '600',
    color: palette.slate900,
    flex: 1,
    textAlign: 'right',
  },

  footnote: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: spacing.sm,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  footnoteText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 19,
    fontWeight: '500',
  },

  guidance: {
    padding: spacing.md,
    backgroundColor: palette.red100,
    borderRadius: radius.md,
    gap: spacing.sm,
  },
  guidanceRow: { flexDirection: 'row', gap: spacing.sm, alignItems: 'flex-start' },
  guidanceCall: { marginTop: spacing.xs },
  guidanceText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    color: palette.red700,
    fontWeight: '500',
  },

  timestamp: { fontSize: 11, color: palette.slate500 },
});
