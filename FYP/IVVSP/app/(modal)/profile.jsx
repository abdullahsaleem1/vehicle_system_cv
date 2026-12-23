import { useEffect, useState } from 'react';
import { Platform, Pressable, StyleSheet, View } from 'react-native';
import { useRouter } from 'expo-router';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import LanguageSwitch from '../../components/common/LanguageSwitch';
import PrimaryButton from '../../components/common/PrimaryButton';
import { endpoints } from '../../services/api';
import { isSecureStorageAvailable } from '../../services/secureStore';
import { confirmAction } from '../../utils/confirm';
import { useAuthStore } from '../../store/authStore';
import { API_BASE_URL, APP_NAME } from '../../constants/config';
import { maskCnic, formatPhone, formatDate } from '../../utils/format';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Profile and session (FR-01, NFR-13, NFR-22).
 *
 * Shows what IVVSP holds about the citizen — CNIC, phone, email — and gives a
 * visible, confirmed way to end the session. Sign-out calls the API first so
 * the refresh token is revoked server-side; the local wipe happens regardless,
 * because a citizen who cannot reach the network must still be able to leave.
 */
export default function ProfileScreen() {
  const router = useRouter();
  const user = useAuthStore((state) => state.user);
  const clearSession = useAuthStore((state) => state.clearSession);

  const [signingOut, setSigningOut] = useState(false);
  const [secureStorage, setSecureStorage] = useState(null);
  const [deletion, setDeletion] = useState(null);

  // Report honestly on the platform: web has no Keychain/Keystore, and a
  // citizen should not believe their JWT is hardware-encrypted when it is
  // sitting in localStorage.
  useEffect(() => {
    let cancelled = false;
    isSecureStorageAvailable().then((available) => {
      if (!cancelled) setSecureStorage(available);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const handleSignOut = () => confirmAction({
    title: 'Sign out of IVVSP?', message: 'You will need your password and a verification code to sign back in.',
    action: 'Sign out', onConfirm: () => confirmSignOut(),
  });

  const confirmSignOut = async () => {
    setSigningOut(true);

    try {
      // Best effort, with a hard 4 s cap. A network failure here must not trap
      // the citizen in a session they asked to leave — the local wipe below is
      // what actually matters, and the refresh token is short-lived anyway.
      await Promise.race([
        endpoints.auth.logout().catch(() => null),
        new Promise((resolve) => setTimeout(resolve, 4000)),
      ]);
    } finally {
      await clearSession();
      setSigningOut(false);
      // The root guard in app/_layout.jsx swaps the groups once the store
      // reports `unauthenticated`, so no navigation call is needed here.
    }
  };

  return (
    <Screen scroll>
      <View style={styles.identity}>
        <View style={styles.avatar}>
          <Text style={styles.avatarText}>
            {initials(user?.fullName)}
          </Text>
        </View>
        <Text style={styles.name}>{user?.fullName ?? 'IVVSP Citizen'}</Text>
        <Text style={styles.email}>{user?.email ?? '—'}</Text>
        {user?.isVerified ? (
          <View style={styles.verified}>
            <Icon source="shield-check" size={14} color={palette.green600} />
            <Text style={styles.verifiedText}>Email verified</Text>
          </View>
        ) : (
          <View style={styles.unverified}>
            <Icon source="alert-circle" size={14} color={palette.amber600} />
            <Text style={styles.unverifiedText}>CNIC not on file</Text>
          </View>
        )}
      </View>

      <Text style={styles.sectionTitle}>Details IVVSP holds</Text>
      <View style={styles.card}>
        <DetailRow icon="card-account-details-outline" label="CNIC" value={maskCnic(user?.cnic)} />
        <Divider />
        <DetailRow icon="cellphone" label="Mobile" value={formatPhone(user?.phone)} />
        <Divider />
        <DetailRow icon="email-outline" label="Email" value={user?.email ?? '—'} />
        {user?.city ? (
          <>
            <Divider />
            <DetailRow icon="map-marker-outline" label="City" value={user.city} />
          </>
        ) : null}
        {user?.createdAt ? (
          <>
            <Divider />
            <DetailRow
              icon="calendar-check-outline"
              label="Member since"
              value={formatDate(user.createdAt)}
            />
          </>
        ) : null}
      </View>

      <Text style={styles.sectionTitle}>Language</Text>
      <LanguageSwitch />

      <Text style={styles.sectionTitle}>Security</Text>
      <View style={styles.card}>
        <DetailRow
          icon={secureStorage ? 'lock-check-outline' : 'lock-open-alert-outline'}
          label="Credential storage"
          value={
            secureStorage === null
              ? 'Checking…'
              : secureStorage
                ? 'Device keystore (encrypted)'
                : Platform.OS === 'web'
                  ? 'Browser local storage (not encrypted)'
                  : 'Unavailable on this device'
          }
          tone={secureStorage ? 'default' : 'warn'}
        />
        <Divider />
        <DetailRow
          icon="two-factor-authentication"
          label="Two-factor sign-in"
          value="Required at every sign-in"
        />
      </View>

      <View style={styles.about}>
        <Text style={styles.appName}>{APP_NAME}</Text>
        <Text style={styles.aboutText}>
          Intelligent Vehicle Verification and Surveillance Platform, a university
          project with demo data. In an emergency dial 15.
        </Text>
        <Text style={styles.endpoint} selectable>
          {API_BASE_URL}
        </Text>
      </View>

      <View style={styles.about}>
        <Text style={styles.aboutText}>
          {deletion ?? 'You can ask staff to delete your account and everything linked to it.'}
        </Text>
        <PrimaryButton label="Ask to delete my data" icon="account-remove-outline" mode="text" compact disabled={Boolean(deletion)} testID="profile-delete"
          onPress={() => confirmAction({ title: 'Ask to delete your data?', message: 'Staff will contact you by email to confirm before anything is deleted.', action: 'Send request',
            onConfirm: () => endpoints.requestDeletion().then((r) => setDeletion(r.data.detail), (e) => setDeletion(e?.message)) })} />
      </View>

      <PrimaryButton
        label="Sign out"
        icon="logout"
        mode="outlined"
        tone="danger"
        onPress={handleSignOut}
        loading={signingOut}
        style={styles.signOut}
        testID="profile-signout"
      />

      <PrimaryButton
        label="Back to home"
        icon="home-outline"
        mode="text"
        onPress={() => router.back()}
        style={styles.back}
        testID="profile-back"
      />
    </Screen>
  );
}

function DetailRow({ icon, label, value, tone = 'default' }) {
  return (
    <Pressable
      style={styles.detailRow}
      accessibilityRole="text"
      accessibilityLabel={`${t(label)}: ${t(value)}`}
    >
      <Icon
        source={icon}
        size={18}
        color={tone === 'warn' ? palette.amber600 : palette.slate500}
      />
      <View style={styles.detailText}>
        <Text style={styles.detailLabel}>{label}</Text>
        <Text
          style={[styles.detailValue, tone === 'warn' && styles.detailValueWarn]}
          selectable
        >
          {value}
        </Text>
      </View>
    </Pressable>
  );
}

function Divider() {
  return <View style={styles.divider} />;
}

function initials(name) {
  const parts = (name ?? '').toString().trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return 'IV';
  const first = parts[0][0] ?? '';
  const last = parts.length > 1 ? parts[parts.length - 1][0] : '';
  return (first + last).toUpperCase();
}

const styles = StyleSheet.create({
  identity: { alignItems: 'center', paddingVertical: spacing.xl },
  avatar: {
    width: 84,
    height: 84,
    borderRadius: 42,
    backgroundColor: palette.blue600,
    alignItems: 'center',
    justifyContent: 'center',
  },
  avatarText: { color: palette.white, fontSize: 30, fontWeight: '800' },
  name: { fontSize: 21, fontWeight: '800', color: palette.slate900, marginTop: spacing.md },
  email: { fontSize: 14, color: palette.slate500, marginTop: 2 },
  verified: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: palette.green100,
    borderRadius: radius.pill,
    paddingHorizontal: spacing.md,
    paddingVertical: 5,
    marginTop: spacing.md,
  },
  verifiedText: { fontSize: 12, fontWeight: '700', color: palette.green600 },
  unverified: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
    backgroundColor: palette.amber100,
    borderRadius: radius.pill,
    paddingHorizontal: spacing.md,
    paddingVertical: 5,
    marginTop: spacing.md,
  },
  unverifiedText: { fontSize: 12, fontWeight: '700', color: palette.amber600 },

  sectionTitle: {
    fontSize: 13,
    fontWeight: '800',
    color: palette.slate500,
    textTransform: 'uppercase',
    letterSpacing: 0.8,
    marginBottom: spacing.sm,
    marginTop: spacing.lg,
  },
  card: {
    backgroundColor: palette.white,
    borderRadius: radius.md,
    borderWidth: 1,
    borderColor: palette.slate200,
    overflow: 'hidden',
  },
  detailRow: {
    flexDirection: 'row',
    gap: spacing.md,
    padding: spacing.md,
    alignItems: 'center',
  },
  detailText: { flex: 1 },
  detailLabel: { fontSize: 12, color: palette.slate500 },
  detailValue: {
    fontSize: 14,
    fontWeight: '600',
    color: palette.slate900,
    marginTop: 1,
  },
  detailValueWarn: { color: palette.amber600 },
  divider: { height: 1, backgroundColor: palette.slate100, marginStart: 42 },

  about: { marginTop: spacing.xl, paddingHorizontal: spacing.sm },
  appName: { fontSize: 13, fontWeight: '800', color: palette.slate700 },
  aboutText: {
    fontSize: 12,
    color: palette.slate500,
    lineHeight: 18,
    marginTop: spacing.xs,
  },
  endpoint: {
    fontSize: 11,
    color: palette.slate300,
    marginTop: spacing.sm,
    fontVariant: ['tabular-nums'],
  },

  signOut: { marginTop: spacing.xl },
  back: { marginTop: spacing.xs },
});
