import { StyleSheet } from 'react-native';
import { Button } from 'react-native-paper';
import { palette, radius, spacing } from '../../constants/colors';
import { mirrored, t } from '../../i18n';

/**
 * Primary action button.
 *
 * Defaults to `loading` and `disabled` together: a submitting form must not be
 * re-tappable, otherwise a double-tap creates two duplicate reports on the
 * server. Paper renders the spinner in place of the icon while loading.
 *
 * IMPORTANT: Paper's `Button` renders its `children` as the label — it has no
 * `label` prop. Passing `label` straight through (as an earlier version did)
 * renders a button with no visible text, so the label is passed as children.
 *
 * `tone="danger"` is for destructive actions (sign out, remove). It recolours
 * the button red rather than introducing a separate component.
 */
const TONES = {
  primary: { fill: palette.blue600, ink: palette.blue600 },
  danger: { fill: palette.red600, ink: palette.red600 },
};

export default function PrimaryButton({
  label,
  onPress,
  loading = false,
  disabled = false,
  mode = 'contained',
  tone = 'primary',
  icon,
  style,
  contentStyle,
  labelStyle,
  textColor,
  compact = false,
  accessibilityLabel,
  accessibilityHint,
  testID,
}) {
  const isDisabled = disabled || loading;
  const colors = TONES[tone] ?? TONES.primary;

  return (
    <Button
      mode={mode}
      onPress={onPress}
      disabled={isDisabled}
      loading={loading}
      icon={icon}
      testID={testID}
      accessibilityLabel={t(accessibilityLabel ?? label)}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      style={[
        styles.button,
        mode === 'contained' && { backgroundColor: isDisabled ? palette.slate200 : colors.fill },
        mode === 'outlined' && [styles.outlined, { borderColor: isDisabled ? palette.slate200 : colors.ink }],
        mode === 'text' && styles.text,
        style,
      ]}
      contentStyle={[compact ? styles.compactContent : styles.content, contentStyle, mirrored() && styles.mirrored]}
      labelStyle={[compact ? styles.compactLabel : styles.label, labelStyle]}
      textColor={
        textColor ??
        (mode === 'contained'
          ? isDisabled
            ? palette.slate500
            : palette.white
          : isDisabled
            ? palette.slate300
            : colors.ink)
      }
    >
      {t(label)}
    </Button>
  );
}

/** Full-width variant pinned to the bottom of a form. */
export function FormSubmitButton({ label, icon, loading, disabled, onPress, testID }) {
  return (
    <PrimaryButton
      label={label}
      icon={icon}
      onPress={onPress}
      loading={loading}
      disabled={disabled}
      style={styles.block}
      testID={testID}
    />
  );
}

const styles = StyleSheet.create({
  button: { marginTop: spacing.xs, borderRadius: radius.md },
  outlined: { borderWidth: 1.4 },
  text: { backgroundColor: 'transparent' },
  content: { height: 52 },
  compactContent: { height: 42 },
  label: { fontWeight: '700', fontSize: 16, letterSpacing: 0.3 },
  compactLabel: { fontWeight: '700', fontSize: 14, letterSpacing: 0.2 },
  // The icon stays before the label: Paper gives it the right margins only in this combination
  mirrored: { direction: 'ltr', flexDirection: 'row-reverse' },
  block: { marginTop: spacing.lg },
});
