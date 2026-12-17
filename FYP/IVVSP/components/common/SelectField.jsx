import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';
import { MaterialCommunityIcons } from '@expo/vector-icons';
import { HelperText, Menu, Text, TextInput } from 'react-native-paper';
import { palette, radius, spacing } from '../../constants/colors';

/**
 * Dropdown select built on Paper's `Menu`.
 *
 * Paper dropped its own `Picker` in v4 in favour of community dropdowns. Rather
 * than add a dependency for one widget, this wraps `Menu` — which is already
 * portal-rendered and therefore escapes the ScrollView clipping that breaks
 * naive inline dropdowns inside the long reporting forms.
 *
 * The closed state renders a `TextInput` with `editable={false}` so the control
 * keeps the same height, outline and error styling as every other field in the
 * form. The tap target is a wrapping `Pressable` because a non-editable
 * `TextInput` swallows presses.
 *
 * Accessibility: the trigger announces itself as a button that expands a list,
 * and the active option carries a check glyph so selection is not signalled by
 * highlight colour alone.
 */
export default function SelectField({
  label,
  value,
  onValueChange,
  options,
  placeholder = 'Select an option',
  error,
  helperText,
  required = false,
  disabled = false,
  containerStyle,
  testID,
}) {
  const [visible, setVisible] = useState(false);

  const selected = options?.find((option) => option.value === value);
  const displayValue = selected?.label ?? '';

  return (
    <View style={[styles.container, containerStyle]}>
      {label ? (
        <Text style={styles.label}>
          {label}
          {required ? <Text style={styles.required}> *</Text> : null}
        </Text>
      ) : null}

      <Menu
        visible={visible}
        onDismiss={() => setVisible(false)}
        anchor={
          <Pressable
            onPress={() => !disabled && setVisible(true)}
            disabled={disabled}
            accessibilityRole="button"
            accessibilityState={{ disabled, expanded: visible }}
            accessibilityLabel={`${label}${required ? ', required' : ''}, ${
              displayValue || 'nothing selected'
            }`}
            accessibilityHint="Opens a list of options"
            testID={testID}
          >
            <TextInput
              mode="outlined"
              value={displayValue}
              placeholder={placeholder}
              error={Boolean(error)}
              editable={false}
              disabled={disabled}
              pointerEvents="none"
              height={52}
              outlineColor={palette.slate200}
              activeOutlineColor={palette.blue600}
              outlineStyle={styles.outline}
              style={styles.input}
              contentStyle={styles.inputContent}
            />
            {/* A plain icon, not TextInput.Icon: that renders a button, and a button inside this Pressable
                (itself a button) is invalid on the web build. */}
            <View pointerEvents="none" style={styles.chevron}>
              <MaterialCommunityIcons name="chevron-down" size={24} color={disabled ? palette.slate300 : palette.slate500} />
            </View>
          </Pressable>
        }
      >
        {/* Only offer a reset once something is selected — an empty "clear"
            row on a fresh form is just a dead tap target. */}
        {displayValue ? (
          <Menu.Item
            title={placeholder}
            onPress={() => {
              onValueChange(null);
              setVisible(false);
            }}
            leadingIcon="close-circle-outline"
            testID={`${testID}-clear`}
          />
        ) : null}

        {options?.map((option) => (
          <Menu.Item
            key={option.value}
            title={option.label}
            onPress={() => {
              onValueChange(option.value);
              setVisible(false);
            }}
            leadingIcon={option.icon}
            trailingIcon={option.value === value ? 'check' : undefined}
            accessibilityLabel={option.label}
            accessibilityState={{ selected: option.value === value }}
            testID={`${testID}-option-${option.value}`}
          />
        ))}
      </Menu>

      <HelperText
        type={error ? 'error' : 'info'}
        visible={Boolean(error || helperText)}
        padding="none"
        style={styles.helper}
      >
        {error ?? helperText ?? ''}
      </HelperText>
    </View>
  );
}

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
  chevron: { position: 'absolute', right: 12, top: 0, bottom: 0, justifyContent: 'center' },
  inputContent: { fontSize: 15, paddingHorizontal: spacing.md, paddingRight: 44 },
  outline: { borderRadius: radius.md },
  helper: { marginTop: spacing.xs, marginLeft: spacing.xs },
});
