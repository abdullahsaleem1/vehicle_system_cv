import { Stack } from 'expo-router';
import { palette } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Auth stack (FR-01).
 *
 * Lives entirely outside the authenticated guard in `app/_layout.jsx`, so a
 * signed-out citizen can never reach a protected screen by deep link.
 *
 * The status bar is handled by `AuthShell`, which owns the brand-blue band
 * every auth screen opens with.
 */
export default function AuthLayout() {
  return (
    <Stack
      screenOptions={{
        headerShown: false,
        contentStyle: { backgroundColor: palette.white },
        animation: 'slide_from_right',
      }}
    >
      <Stack.Screen name="login" options={{ title: t('Sign In') }} />
      <Stack.Screen name="register" options={{ title: t('Create Account') }} />
      <Stack.Screen name="verify-otp" options={{ title: t('Verify Your Number') }} />
    </Stack>
  );
}
