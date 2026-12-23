import { Linking, Platform, StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import PrimaryButton from './PrimaryButton';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Emergency numbers as one-tap calls.
 *
 * The app tells a frightened citizen to "dial 15" in several places. Making
 * them leave the app, open the dialer and type it is avoidable friction at the
 * worst possible moment, so the numbers are buttons that open the dialer
 * pre-filled. (`tel:` opens the dialer; it never places the call itself.)
 */
export const EMERGENCY_NUMBERS = {
  police: { number: '15', label: 'Police 15', icon: 'police-badge-outline' },
  rescue: { number: '1122', label: 'Rescue 1122', icon: 'ambulance' },
};

export function dialNumber(number) {
  Linking.openURL(`tel:${number}`).catch(() => {
    // Tablets / web without telephony: nothing to open. The number is still
    // printed on the button, so the citizen can dial it from another phone.
  });
}

export default function EmergencyCallout({
  title = 'Is anyone in immediate danger?',
  body = 'Do not wait to use this app. Call the police or rescue now, and report here afterwards if you can.',
  style,
}) {
  return (
    <View style={[styles.box, style]} accessibilityRole="alert">
      <View style={styles.head}>
        <Icon source="phone-alert" size={20} color={palette.red600} />
        <View style={styles.text}>
          <Text style={styles.title}>{title}</Text>
          <Text style={styles.body}>{body}</Text>
        </View>
      </View>
      <View style={styles.actions}>
        {Object.values(EMERGENCY_NUMBERS).map((item) => (
          <PrimaryButton
            key={item.number}
            label={item.label}
            icon={item.icon}
            tone="danger"
            mode={item.number === '15' ? 'contained' : 'outlined'}
            compact
            onPress={() => dialNumber(item.number)}
            accessibilityHint={
              Platform.OS === 'web' ? undefined : t('Opens your phone dialer with {number}', { number: item.number })
            }
            style={styles.action}
            testID={`emergency-call-${item.number}`}
          />
        ))}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  box: {
    backgroundColor: palette.red100,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  head: { flexDirection: 'row', gap: spacing.md },
  text: { flex: 1 },
  title: { fontSize: 14, fontWeight: '800', color: palette.red700 },
  body: { fontSize: 12, color: palette.slate700, lineHeight: 17, marginTop: 2 },
  actions: { flexDirection: 'row', gap: spacing.sm, marginTop: spacing.md },
  action: { flex: 1, marginTop: 0 },
});
