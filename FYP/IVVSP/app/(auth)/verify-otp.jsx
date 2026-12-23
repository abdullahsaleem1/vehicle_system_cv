import { useEffect, useRef, useState, useCallback } from 'react';
import { View, Pressable, StyleSheet } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { Text } from '../../i18n/Text';

import AuthShell from '../../components/auth/AuthShell';
import FormField from '../../components/common/FormField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { InlineError } from '../../components/common/States';
import { endpoints, unwrap } from '../../services/api';
import { useAuthStore } from '../../store/authStore';
import { validateOtp } from '../../utils/validation';
import { palette, spacing } from '../../constants/colors';
import { t } from '../../i18n';

const OTP_LENGTH = 6;
const RESEND_COOLDOWN_SECONDS = 30;

/**
 * OTP verification (FR-01, NFR-13).
 *
 * This is the only screen in the app that mints a session. It owns:
 *  - the resend cooldown, so the citizen cannot burn the server's rate limit
 *  - local attempt counting, mirroring the server's own limit of 5
 *  - the transition into an authenticated session
 *
 * On success we do NOT navigate manually. `Stack.Protected` in `app/_layout.jsx`
 * observes the store and swaps the auth group for the protected groups by
 * itself — navigating here as well would race with that swap.
 */
export default function VerifyOtpScreen() {
  const router = useRouter();
  const params = useLocalSearchParams();
  // challengeId: after the password step; userId: straight after registration
  const { challengeId, userId } = params;
  const [maskedDestination, setMaskedDestination] = useState(params.maskedDestination);
  const [devOtp, setDevOtp] = useState(params.devOtp);
  const setSession = useAuthStore((s) => s.setSession);

  const [otp, setOtp] = useState('');
  const [error, setError] = useState('');
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [attempts, setAttempts] = useState(0);
  const [secondsLeft, setSecondsLeft] = useState(RESEND_COOLDOWN_SECONDS);

  const locked = attempts >= 5;

  // Resend cooldown timer.
  useEffect(() => {
    if (secondsLeft <= 0) return undefined;
    const id = setTimeout(() => setSecondsLeft((s) => s - 1), 1000);
    return () => clearTimeout(id);
  }, [secondsLeft]);

  /**
   * `explicitOtp` exists because of auto-submit.
   *
   * `onChangeText` fires with the finished 6-digit code and calls this in the
   * same tick as `setOtp`. State updates do not land until after the handler
   * returns, so reading `otp` from the closure here would still see FIVE digits
   * and `validateOtp` would reject a code the citizen had just typed correctly.
   * The caller passes the value it already has; the button passes nothing and
   * falls back to state, which is correct because a tap always happens after
   * the state has settled.
   */
  const handleVerify = useCallback(async (explicitOtp) => {
    const code = (explicitOtp ?? otp).replace(/\D/g, '');

    const otpError = validateOtp(code);
    if (otpError) {
      setError(otpError);
      return;
    }
    if (locked) {
      setFormError('Too many incorrect attempts. Request a new code.');
      return;
    }
    // Auto-submit + a manual tap (or a paste) could otherwise send the same
    // code twice and burn one of the five attempts on a duplicate.
    if (submitting) return;

    setError('');
    setFormError('');
    setSubmitting(true);

    try {
      const response = await endpoints.auth.verifyOtp({
        challengeId,
        userId,
        otp: code,
      });
      const payload = unwrap(response);

      await setSession({
        user: payload.user,
        accessToken: payload.accessToken,
        refreshToken: payload.refreshToken,
        mediaToken: payload.mediaToken,
      });
      // Session established — the root guard handles the transition.
    } catch (err) {
      const message = err?.message ?? 'Verification failed.';
      setAttempts((a) => a + 1);
      setOtp('');

      // 423/429 means the server has locked the challenge; force a resend.
      if (err?.status === 401) {
        setFormError('This sign-in attempt has expired. Go back and sign in again.');
      } else if (err?.status === 423 || err?.status === 429) {
        setFormError('This code has expired or was used too many times. Request a new one.');
        setSecondsLeft(0);
      } else {
        setFormError(message);
      }
    } finally {
      setSubmitting(false);
    }
  }, [otp, challengeId, userId, locked, submitting, setSession]);

  const handleResend = useCallback(async () => {
    if (secondsLeft > 0) return;
    setFormError('');
    setOtp('');
    try {
      const sent = unwrap(await endpoints.auth.resendOtp({ challengeId, userId }));
      setMaskedDestination(sent.maskedDestination ?? maskedDestination);
      setDevOtp(sent.devOtp ?? '');
      setAttempts(0);
      setSecondsLeft(RESEND_COOLDOWN_SECONDS);
    } catch (err) {
      if (err?.status === 401) router.back();      // the sign-in attempt expired: start again
      else setFormError(err?.message ?? 'Could not send a new code.');
    }
  }, [secondsLeft, router, challengeId, userId, maskedDestination]);

  return (
    <AuthShell
      title={userId ? 'Verify your email' : 'Enter your sign-in code'}
      subtitle={
        maskedDestination
          ? t('Enter the {digits}-digit code sent to {address}.', { digits: OTP_LENGTH, address: maskedDestination })
          : t('Enter the {digits}-digit code we sent you.', { digits: OTP_LENGTH })
      }
      icon="message-badge-outline"
      footer={
        <Pressable
          onPress={handleResend}
          disabled={secondsLeft > 0}
          accessibilityRole="button"
          accessibilityLabel={
            secondsLeft > 0 ? t('Resend available in {seconds} seconds', { seconds: secondsLeft }) : t('Resend code')
          }
          hitSlop={12}
        >
          <Text style={[styles.footerLink, secondsLeft > 0 && styles.footerLinkDim]}>
            {secondsLeft > 0 ? t('Resend code in {seconds}s', { seconds: secondsLeft }) : 'Resend code'}
          </Text>
        </Pressable>
      }
    >
      <InlineError message={formError} />

      {/*
        Dev affordance. The backend only returns devOtp when NODE_ENV is not
        production; this renders nothing in a real build.
      */}
      {__DEV__ && devOtp ? (
        <View style={styles.devHint}>
          <Text style={styles.devText}>
            Dev only — server returned code <Text style={styles.devCode}>{devOtp}</Text>
          </Text>
        </View>
      ) : null}

      <FormField
        label={t('{digits}-digit code', { digits: OTP_LENGTH })}
        value={otp}
        onChangeText={(text) => {
          const digits = text.replace(/\D/g, '').slice(0, OTP_LENGTH);
          setOtp(digits);
          setError(undefined);
          // Auto-submit once every digit is present — fewer taps on mobile.
          // Pass `digits` explicitly; see the note on handleVerify.
          if (digits.length === OTP_LENGTH) handleVerify(digits);
        }}
        error={error}
        keyboardType="number-pad"
        textContentType="oneTimeCode"
        autoComplete="sms-otp"
        maxLength={OTP_LENGTH}
        style={styles.otpInput}
        contentStyle={styles.otpContent}
        required
      />

      <View style={styles.attemptsRow}>
        {[0, 1, 2, 3, 4].map((i) => (
          <View
            key={i}
            style={[styles.attemptDot, i < attempts && styles.attemptDotUsed]}
          />
        ))}
        <Text style={styles.attemptsText}>
          {locked ? 'Attempts exhausted' : t('{count} attempts remaining', { count: 5 - attempts })}
        </Text>
      </View>

      <PrimaryButton
        label="Verify and continue"
        onPress={handleVerify}
        loading={submitting}
        disabled={locked || otp.length < OTP_LENGTH}
        icon="check"
        testID="otp-submit"
      />
    </AuthShell>
  );
}

const styles = StyleSheet.create({
  otpInput: { backgroundColor: palette.white, fontSize: 24, letterSpacing: 10, textAlign: 'center' },
  otpContent: { paddingVertical: spacing.md },
  attemptsRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    marginBottom: spacing.lg,
  },
  attemptDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
    backgroundColor: palette.slate200,
  },
  attemptDotUsed: { backgroundColor: palette.red600 },
  attemptsText: { fontSize: 12, color: palette.slate500, marginStart: spacing.xs },
  devHint: {
    backgroundColor: palette.amber100,
    borderRadius: 10,
    padding: spacing.md,
    marginBottom: spacing.md,
  },
  devText: { color: palette.amber600, fontSize: 13 },
  devCode: { fontWeight: '800', letterSpacing: 2 },
  // The footer sits on the white sheet, not on the blue band — white text
  // here made "Resend code" invisible.
  footerLink: { color: palette.blue800, fontWeight: '700', fontSize: 14 },
  footerLinkDim: { color: palette.slate500, fontWeight: '600' },
});
