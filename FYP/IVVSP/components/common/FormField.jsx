import { forwardRef } from 'react';
import { View, StyleSheet } from 'react-native';
import { TextInput } from 'react-native-paper';
import { HelperText, Text } from '../../i18n/Text';
import { palette, radius, spacing } from '../../constants/colors';
import { t, textStart } from '../../i18n';

/**
 * Labelled text input with inline validation (FR-01, FR-10, FR-12–15).
 *
 * The label sits ABOVE the field rather than floating inside it — that is the
 * layout the IVVSP design language uses, and it keeps every form in the app
 * reading the same way at a glance.
 *
 * Passing no `label` switches the field to placeholder-only mode, which is
 * what the sign-in / sign-up screens use.
 *
 * `ref` is forwarded to the underlying Paper `TextInput` so screens can move
 * focus between fields without maintaining extra state.
 */
const FormField = forwardRef(function FormField(
  {
    label,
    value,
    onChangeText,
    error,
    helperText,
    required = false,
    multiline = false,
    numberOfLines = 4,
    placeholder,
    left,
    right,
    containerStyle,
    ...textInputProps
  },
  ref,
) {
  const hasError = Boolean(error);
  // Placeholder-only fields still need an accessible name.
  const accessibleName = label || placeholder;

  return (
    <View style={[styles.container, containerStyle]}>
      {label ? (
        <Text style={styles.label}>
          {label}
          {required ? <Text style={styles.required}> *</Text> : null}
        </Text>
      ) : null}

      <TextInput
        ref={ref}
        mode="outlined"
        value={value}
        onChangeText={onChangeText}
        error={hasError}
        multiline={multiline}
        numberOfLines={multiline ? numberOfLines : 1}
        placeholder={t(placeholder)}
        placeholderTextColor={palette.slate300}
        left={left}
        right={right}
        height={multiline ? undefined : 52}
        outlineColor={palette.slate200}
        activeOutlineColor={palette.blue600}
        outlineStyle={styles.outline}
        style={multiline ? styles.multiline : styles.input}
        contentStyle={[multiline ? styles.multilineContent : styles.inputContent, textStart()]}
        accessibilityLabel={
          required && label ? t('{label}, required', { label: t(label) }) : t(accessibleName)
        }
        // Announce the error to screen readers as it appears.
        accessibilityHint={t(hasError ? error : helperText)}
        {...textInputProps}
      />

      {hasError ? (
        <HelperText type="error" visible padding="none" style={styles.helper}>
          {error}
        </HelperText>
      ) : helperText ? (
        <HelperText type="info" visible padding="none" style={styles.helper}>
          {helperText}
        </HelperText>
      ) : null}
    </View>
  );
});

const styles = StyleSheet.create({
  container: { marginBottom: spacing.md },
  label: {
    fontSize: 13,
    fontWeight: '600',
    color: palette.slate700,
    marginBottom: spacing.xs,
    letterSpacing: 0.1,
  },
  required: { color: palette.red600 },
  input: { backgroundColor: palette.white, fontSize: 15 },
  inputContent: { fontSize: 15, paddingHorizontal: spacing.md },
  outline: { borderRadius: radius.md },
  multiline: { backgroundColor: palette.white, fontSize: 15 },
  multilineContent: { paddingTop: spacing.md, paddingHorizontal: spacing.md, textAlignVertical: 'top' },
  helper: { marginTop: spacing.xs, marginStart: spacing.xs },
});

export default FormField;
