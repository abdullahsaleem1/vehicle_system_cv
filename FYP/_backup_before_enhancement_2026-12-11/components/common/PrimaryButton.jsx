import { StyleSheet } from 'react-native';
import { Button } from 'react-native-paper';
import { palette, radius, spacing } from '../../constants/colors';

/**
 * Primary action button.
 *
 * Defaults to `loading` and `disabled` together: a submitting form must not be
 * re-tappable, otherwise a double-tap creates two duplicate reports on the
 * server. Paper renders the spinner in place of the icon while loading.
 */
export default function PrimaryButton({
  label,
  onPress,
  loading = false,
  disabled = false,
  mode = 'contained',
  icon,
  style,
  compact = false,
  testID,
}) {
  const isDisabled = disabled || loading;

  return (
    <Button
      mode={mode}
      label={label}
      onPress={onPress}
      disabled={isDisabled}
      loading={loading}
      icon={icon}
      testID={testID}
      accessibilityLabel={label}
      accessibilityState={{ disabled: isDisabled, busy: loading }}
      style={[
        styles.button,
        { borderRadius: radius.md },
        mode === 'contained' && styles.contained,
        mode === 'outlined' && styles.outlined,
        mode === 'text' && styles.text,
      ]}
      contentStyle={compact ? styles.compactContent : styles.content}
      labelStyle={styles.label}
      textColor={mode === 'contained' ? palette.white : palette.blue600}
    />
  );
}

/** Full-width variant pinned to the bottom of a form. */
export function FormSubmitButton({ label, loading, disabled, onPress, testID }) {
  return (
    <PrimaryButton
      label={label}
      onPress={onPress}
      loading={loading}
      disabled={disabled}
      style={styles.block}
      testID={testID}
    />
  );
}

const styles = StyleSheet.create({
  button: { marginTop: spacing.xs },
  contained: { backgroundColor: palette.blue600 },
  outlined: { borderColor: palette.blue600, borderWidth: 1.4 },
  text: { backgroundColor: 'transparent' },
  content: { height: 52 },
  compactContent: { height: 40 },
  label: { fontWeight: '700', fontSize: 16, letterSpacing: 0.3 },
  block: { marginTop: spacing.md },
});
