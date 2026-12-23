import { ScrollView, View, StyleSheet, KeyboardAvoidingView, Platform } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';
import LanguageSwitch from '../common/LanguageSwitch';
import { StatusBar } from 'expo-status-bar';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import { palette, spacing } from '../../constants/colors';

/**
 * Branded shell for the unauthenticated flow (FR-01).
 *
 * The layout mirrors the IVVSP sign-in / sign-up design: a solid brand-blue
 * band across the top of the screen, the platform crest and wordmark centred
 * underneath it, then the form on a clean white sheet.
 *
 * The blue band collapses as content grows so the keyboard can cover the
 * inputs without pushing the submit button off-screen on short devices.
 *
 * `title` / `subtitle` are optional — the sign-in and sign-up screens let the
 * brand lockup do the talking, exactly like the reference design.
 */
export default function AuthShell({
  title,
  subtitle,
  icon = 'shield-check-outline',
  children,
  footer,
}) {
  const insets = useSafeAreaInsets();

  return (
    <KeyboardAvoidingView
      style={styles.root}
      behavior={Platform.OS === 'ios' ? 'padding' : undefined}
    >
      {/* The band under the status bar is brand blue, so the glyphs on top of
          it have to be light. Mounted here so it wins over the app default. */}
      <StatusBar style="light" />

      <View style={[styles.brandBand, { paddingTop: insets.top + spacing.md }]}>
        <View style={styles.bandInner}>
          <Icon source={icon} size={18} color="rgba(255,255,255,0.92)" />
          <Text style={[styles.bandWordmark, styles.bandGrow]}>IVVSP</Text>
          <LanguageSwitch onColour />
        </View>
      </View>

      <ScrollView
        contentContainerStyle={[
          styles.scroll,
          { paddingBottom: insets.bottom + spacing.xl },
        ]}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
      >
        <View style={styles.brand}>
          {/* The crest is a bare outline glyph — the reference design puts it
              straight onto the white sheet with no tile behind it. */}
          <Icon source="shield-check-outline" size={64} color={palette.green800} />
          <Text style={styles.wordmark}>IVVSP</Text>
          <Text style={styles.brandSub}>
            {'Intelligent Vehicle Verification &\nSurveillance Platform'}
          </Text>
          <Text style={styles.tagline}>
            Safer Roads | Safer Communities | A Smarter Pakistan
          </Text>
        </View>

        {title ? <Text style={styles.title}>{title}</Text> : null}
        {subtitle ? <Text style={styles.subtitle}>{subtitle}</Text> : null}

        {children}

        {footer ? <View style={styles.footer}>{footer}</View> : null}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: palette.white },

  brandBand: {
    backgroundColor: palette.blue600,
    paddingHorizontal: spacing.lg,
    paddingBottom: spacing.md,
  },
  bandInner: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: spacing.sm,
  },
  bandWordmark: {
    color: palette.white,
    fontSize: 15,
    fontWeight: '800',
    letterSpacing: 3,
  },
  bandGrow: { flex: 1 },

  scroll: {
    width: '100%',
    maxWidth: 520,
    alignSelf: 'center',
    flexGrow: 1,
    paddingHorizontal: spacing.lg,
    paddingTop: spacing.xl,
  },

  brand: { alignItems: 'center', marginBottom: spacing.xl },
  wordmark: {
    fontSize: 30,
    fontWeight: '800',
    letterSpacing: 4,
    color: palette.blue600,
    marginTop: spacing.md,
  },
  brandSub: {
    fontSize: 13,
    textAlign: 'center',
    marginTop: spacing.sm,
    lineHeight: 19,
    color: palette.slate500,
  },
  tagline: {
    fontSize: 12,
    textAlign: 'center',
    marginTop: spacing.xs,
    // slate500, not slate300: the lighter grey was ~3:1 on white, below the
    // WCAG AA 4.5:1 minimum for text this small.
    color: palette.slate500,
  },

  title: {
    fontSize: 20,
    fontWeight: '700',
    color: palette.slate900,
    textAlign: 'center',
    marginBottom: spacing.xs,
  },
  subtitle: {
    fontSize: 13,
    color: palette.slate500,
    marginBottom: spacing.lg,
    lineHeight: 19,
    textAlign: 'center',
  },

  footer: { alignItems: 'center', marginTop: spacing.lg },
});
