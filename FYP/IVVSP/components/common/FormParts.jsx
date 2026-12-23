import { StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import { palette, spacing } from '../../constants/colors';

/**
 * Small structural pieces shared by every submission form (FR-12–FR-15).
 *
 * Each form used to define its own `intro`, `sectionTitle` and `legal` styles
 * by copy-paste, and they had already drifted (different sizes, one form had
 * no intro at all). Keeping them here makes the four forms read as one system.
 */

const TONES = {
  blue: { surface: palette.blue100, color: palette.blue800 },
  red: { surface: palette.red100, color: palette.red600 },
  amber: { surface: palette.amber100, color: palette.amber700 },
  green: { surface: palette.green100, color: palette.green800 },
};

/** Icon + title + one-line purpose at the top of a form. */
export function FormIntro({ icon, title, body, tone = 'blue' }) {
  const colors = TONES[tone] ?? TONES.blue;
  return (
    <View style={styles.intro}>
      <View style={[styles.introIcon, { backgroundColor: colors.surface }]}>
        <Icon source={icon} size={24} color={colors.color} />
      </View>
      <View style={styles.introText}>
        <Text style={styles.introTitle} accessibilityRole="header">
          {title}
        </Text>
        {body ? <Text style={styles.introBody}>{body}</Text> : null}
      </View>
    </View>
  );
}

/**
 * Numbered section heading. The step number gives a long form a sense of
 * progress ("I'm on 3 of 4") without the complexity of a multi-page wizard.
 */
export function SectionHeading({ step, title, hint }) {
  return (
    <View style={styles.section}>
      <View style={styles.sectionRow}>
        {step ? (
          <View style={styles.stepDot}>
            <Text style={styles.stepText}>{step}</Text>
          </View>
        ) : null}
        <Text style={styles.sectionTitle} accessibilityRole="header">
          {title}
        </Text>
      </View>
      {hint ? <Text style={styles.sectionHint}>{hint}</Text> : null}
    </View>
  );
}

/** Centered legal / disclosure line under the submit button. */
export function FinePrint({ children }) {
  return <Text style={styles.finePrint}>{children}</Text>;
}

const styles = StyleSheet.create({
  intro: { flexDirection: 'row', gap: spacing.md, marginBottom: spacing.lg },
  introIcon: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
  },
  introText: { flex: 1 },
  introTitle: { fontSize: 18, fontWeight: '800', color: palette.slate900 },
  introBody: { fontSize: 13, color: palette.slate500, marginTop: 2, lineHeight: 18 },

  section: { marginTop: spacing.lg, marginBottom: spacing.md },
  sectionRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  stepDot: {
    width: 22,
    height: 22,
    borderRadius: 11,
    backgroundColor: palette.blue600,
    alignItems: 'center',
    justifyContent: 'center',
  },
  stepText: { color: palette.white, fontSize: 12, fontWeight: '800' },
  sectionTitle: { fontSize: 15, fontWeight: '800', color: palette.slate900 },
  sectionHint: { fontSize: 12, color: palette.slate500, marginTop: 4, lineHeight: 17 },

  finePrint: {
    fontSize: 11,
    color: palette.slate500,
    lineHeight: 16,
    textAlign: 'center',
    marginTop: spacing.lg,
  },
});
