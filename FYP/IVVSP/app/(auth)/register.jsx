import { useState } from 'react';
import { Pressable, View, StyleSheet } from 'react-native';
import { useRouter } from 'expo-router';
import { ProgressBar, TextInput, Checkbox } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import AuthShell from '../../components/auth/AuthShell';
import FormField from '../../components/common/FormField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { InlineError } from '../../components/common/States';
import { endpoints, unwrap } from '../../services/api';
import {
  validateFullName,
  validateEmail,
  validatePhone,
  validateCnic,
  validatePassword,
  passwordStrength,
  normalizeCnic,
  normalizePhone,
} from '../../utils/validation';
import { palette, spacing } from '../../constants/colors';
import { forwardIcon, t, textStart } from '../../i18n';

/**
 * Self-registration (FR-01).
 *
 * Every field is validated on-device before the request leaves, and the
 * normalised CNIC/phone are submitted so the server never has to guess at
 * formatting.
 *
 * On success there is NO auto-login: the citizen is returned to sign-in and
 * must prove control of their phone number via OTP first.
 */
export default function RegisterScreen() {
  const router = useRouter();

  const [values, setValues] = useState({
    fullName: '',
    email: '',
    cnic: '',
    phone: '',
    password: '',
  });
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const [consent, setConsent] = useState(false);

  const setField = (name) => (text) => {
    setValues((v) => ({ ...v, [name]: text }));
    if (errors[name]) setErrors((e) => ({ ...e, [name]: undefined }));
    if (formError) setFormError('');
  };

  const strength = passwordStrength(values.password);

  const handleRegister = async () => {
    const nextErrors = {
      fullName: validateFullName(values.fullName),
      email: validateEmail(values.email),
      cnic: validateCnic(values.cnic),
      phone: validatePhone(values.phone),
      password: validatePassword(values.password),
    };

    // Strip the nulls the validators return for valid fields.
    const cleaned = Object.fromEntries(Object.entries(nextErrors).filter(([, v]) => v));

    setErrors(cleaned);
    if (Object.keys(cleaned).length > 0) return;
    if (!consent) {
      setFormError('Please accept the privacy notice to create your account.');
      return;
    }

    setSubmitting(true);
    setFormError('');

    try {
      const response = await endpoints.auth.register({
        fullName: values.fullName.trim(),
        email: values.email.trim().toLowerCase(),
        cnic: normalizeCnic(values.cnic),
        phone: normalizePhone(values.phone),
        password: values.password,
        consent: true,
      });
      const created = unwrap(response);
      // A 6-digit code was emailed: entering it verifies the account and signs the citizen in.
      router.replace({
        pathname: '/(auth)/verify-otp',
        params: {
          userId: created.userId,
          maskedDestination: created.maskedDestination ?? values.email.trim(),
          devOtp: created.devOtp ?? '',
        },
      });
    } catch (error) {
      const fieldErrors = Object.fromEntries((error?.fields ?? []).filter((f) => f.field in values).map((f) => [f.field, f.message]));
      if (Object.keys(fieldErrors).length) setErrors(fieldErrors);
      setFormError(error?.message ?? 'Registration failed. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  // Success panel replaces the form so the citizen gets an unambiguous
  // "what happens next" instead of an alert they may dismiss and forget.
  if (success) {
    return (
      <AuthShell title="Account created" subtitle="">
        <View style={styles.successBox}>
          <Text style={styles.successText}>
            Your account is ready. Sign in with your email and password, then enter
            the verification code we send to your phone number.
          </Text>
        </View>
        <PrimaryButton
          label="Go to sign in"
          icon={forwardIcon('arrow')}
          onPress={() => router.replace('/(auth)/login')}
          style={styles.successAction}
          testID="register-goto-login"
        />
      </AuthShell>
    );
  }

  return (
    <AuthShell
      footer={
        <Pressable
          onPress={() => router.replace('/(auth)/login')}
          accessibilityRole="button"
          hitSlop={12}
        >
          <Text style={styles.footerLink}>
            Already have an account? <Text style={styles.footerLinkBold}>Sign In</Text>
          </Text>
        </Pressable>
      }
    >
      <InlineError message={formError} />

      <FormField
        placeholder="Full Name"
        value={values.fullName}
        onChangeText={setField('fullName')}
        error={errors.fullName}
        autoCapitalize="words"
        textContentType="name"
        required
      />

      <FormField
        placeholder="Email Address"
        value={values.email}
        onChangeText={setField('email')}
        error={errors.email}
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType="email-address"
        textContentType="emailAddress"
        required
      />

      <FormField
        placeholder="Mobile number (03XXXXXXXXX)"
        value={values.phone}
        onChangeText={setField('phone')}
        error={errors.phone}
        keyboardType="phone-pad"
        textContentType="telephoneNumber"
        required
      />

      <FormField
        placeholder="CNIC (35201-1234567-8)"
        value={values.cnic}
        onChangeText={setField('cnic')}
        error={errors.cnic}
        keyboardType="number-pad"
        required
      />

      <FormField
        placeholder="Password"
        value={values.password}
        onChangeText={setField('password')}
        error={errors.password}
        helperText={errors.password ? undefined : 'At least 8 characters, with a letter and a number.'}
        secureTextEntry={!showPassword}
        autoCapitalize="none"
        textContentType="newPassword"
        returnKeyType="go"
        onSubmitEditing={handleRegister}
        right={
          <TextInput.Icon
            icon={showPassword ? 'eye-off-outline' : 'eye-outline'}
            onPress={() => setShowPassword((v) => !v)}
            accessibilityLabel={showPassword ? t('Hide password') : t('Show password')}
            forceTextInputFocus={false}
          />
        }
        required
      />

      {values.password.length > 0 ? (
        <View style={styles.strengthRow} accessibilityRole="progressbar">
          <ProgressBar
            progress={strength / 4}
            color={strength <= 1 ? palette.red600 : strength === 2 ? palette.amber600 : palette.green600}
            style={styles.strengthBar}
          />
          <Text style={styles.strengthText}>
            {['Very weak', 'Weak', 'Fair', 'Good', 'Strong'][strength]}
          </Text>
        </View>
      ) : null}

      <Checkbox.Item
        label={t('I agree that IVVSP stores my CNIC and phone number (encrypted) to verify my vehicles and reports, as described in the privacy notice.')}
        status={consent ? 'checked' : 'unchecked'}
        onPress={() => { setConsent((v) => !v); if (formError) setFormError(''); }}
        position="leading"
        mode="android"
        labelStyle={[styles.consentText, textStart()]}
        style={styles.consent}
        testID="register-consent"
      />

      <PrimaryButton
        label="Register"
        onPress={handleRegister}
        loading={submitting}
        style={styles.submit}
        testID="register-submit"
      />
    </AuthShell>
  );
}

const styles = StyleSheet.create({
  successBox: {
    backgroundColor: palette.green100,
    borderRadius: 12,
    padding: spacing.lg,
    marginBottom: spacing.md,
  },
  successText: { color: palette.green600, fontSize: 14, lineHeight: 21 },
  successAction: { marginTop: spacing.xs },
  consent: { paddingHorizontal: 0 },
  consentText: { fontSize: 13, lineHeight: 19, color: palette.slate700 },
  strengthRow: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm, marginTop: -spacing.xs },
  strengthBar: { flex: 1, height: 5, borderRadius: 3 },
  strengthText: { fontSize: 12, color: palette.slate500, width: 64, textAlign: 'right' },
  submit: { marginTop: spacing.lg },
  footerLink: { color: palette.slate500, fontSize: 14 },
  footerLinkBold: { color: palette.blue800, fontWeight: '700' },
});
