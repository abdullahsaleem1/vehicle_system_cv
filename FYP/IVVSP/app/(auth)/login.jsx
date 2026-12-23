import { useState, useRef } from 'react';
import { View, Pressable, StyleSheet } from 'react-native';
import { useRouter } from 'expo-router';
import { TextInput } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import AuthShell from '../../components/auth/AuthShell';
import FormField from '../../components/common/FormField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { InlineError } from '../../components/common/States';
import { endpoints, unwrap } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { validateEmail } from '../../utils/validation';
import { palette, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Sign-in (FR-01).
 *
 * Step 1 of 2: a successful password check does NOT return tokens. It returns
 * an OTP challenge, and the citizen is pushed to `verify-otp`. Enforcing that
 * split here is what makes the 2FA requirement (NFR-13) meaningful rather than
 * decorative.
 */
export default function LoginScreen() {
  const router = useRouter();
  const passwordRef = useRef(null);

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [errors, setErrors] = useState({});
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleLogin = async () => {
    const nextErrors = {};
    const emailError = validateEmail(email);
    if (emailError) nextErrors.email = emailError;
    if (!password) nextErrors.password = 'Password is required.';

    setErrors(nextErrors);
    if (Object.keys(nextErrors).length > 0) return;

    setSubmitting(true);
    setFormError('');

    try {
      const response = await endpoints.auth.login({ email: email.trim(), password });
      const challenge = unwrap(response);
      if (challenge.session) {
        await useAuthStore.getState().setSession(challenge.session);
        return;
      }

      // Hand the challenge to the verification screen; it owns the timer,
      // resend and retry-attempt limits from here on.
      router.push({
        pathname: '/(auth)/verify-otp',
        params: {
          challengeId: challenge.challengeId,
          maskedDestination: challenge.maskedDestination ?? email.trim(),
          // Dev convenience only — the API omits this in production.
          devOtp: challenge.devOtp ?? '',
        },
      });
    } catch (error) {
      setFormError(error?.message ?? 'Sign in failed. Please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthShell
      footer={
        <Pressable
          onPress={() => router.push('/(auth)/register')}
          accessibilityRole="button"
          hitSlop={12}
        >
          <Text style={styles.footerLink}>
            Don&apos;t have an account?{' '}
            <Text style={styles.footerLinkBold}>Register</Text>
          </Text>
        </Pressable>
      }
    >
      <InlineError message={formError} />

      <FormField
        placeholder="Email Address"
        value={email}
        onChangeText={(text) => {
          setEmail(text);
          if (errors.email) setErrors((e) => ({ ...e, email: undefined }));
        }}
        error={errors.email}
        autoCapitalize="none"
        autoCorrect={false}
        keyboardType="email-address"
        textContentType="emailAddress"
        returnKeyType="next"
        onSubmitEditing={() => passwordRef.current?.focus()}
        required
      />

      <FormField
        ref={passwordRef}
        placeholder="Password"
        value={password}
        onChangeText={(text) => {
          setPassword(text);
          if (errors.password) setErrors((e) => ({ ...e, password: undefined }));
        }}
        error={errors.password}
        secureTextEntry={!showPassword}
        autoCapitalize="none"
        textContentType="password"
        returnKeyType="go"
        onSubmitEditing={handleLogin}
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

      <View style={styles.actions}>
        <PrimaryButton
          label="Sign In"
          onPress={handleLogin}
          loading={submitting}
          testID="login-submit"
        />
      </View>
    </AuthShell>
  );
}

const styles = StyleSheet.create({
  actions: { marginTop: spacing.xs },
  footerLink: { color: palette.slate500, fontSize: 14 },
  footerLinkBold: { color: palette.blue800, fontWeight: '700' },
});
