import { MD3LightTheme } from 'react-native-paper';
import { palette, VEHICLE_STATUS_COLORS, VEHICLE_STATUS_SURFACE } from './colors';

/**
 * React Native Paper theme (MD3).
 *
 * The status tokens (FR-10) live alongside the MD3 palette rather than inside
 * it, because MD3 reserves `error` for generic failures — a stolen vehicle and
 * a failed form submit are different concepts and must not share a colour.
 */
export const IVVSPTheme = {
  ...MD3LightTheme,
  roundness: 12,
  colors: {
    ...MD3LightTheme.colors,
    primary: palette.blue600,
    onPrimary: palette.white,
    primaryContainer: palette.blue100,
    onPrimaryContainer: palette.blue900,

    secondary: palette.blue700,
    onSecondary: palette.white,
    secondaryContainer: palette.blue50,
    onSecondaryContainer: palette.blue900,

    // Generic failure only. Never use this to mean "stolen".
    error: palette.red600,
    onError: palette.white,
    errorContainer: palette.red100,
    onErrorContainer: palette.red600,

    success: palette.green600,
    successContainer: palette.green100,
    onSuccessContainer: palette.green600,

    warning: palette.amber600,
    warningContainer: palette.amber100,
    onWarningContainer: palette.amber600,

    background: palette.slate50,
    onBackground: palette.slate900,
    surface: palette.white,
    onSurface: palette.slate900,
    surfaceVariant: palette.slate100,
    onSurfaceVariant: palette.slate700,
    outline: palette.slate300,
    outlineVariant: palette.slate200,
  },

  /** Custom extension: consumed by <StatusBadge /> and <VehicleStatusCard />. */
  status: {
    REGISTERED: {
      color: VEHICLE_STATUS_COLORS.REGISTERED,
      background: VEHICLE_STATUS_SURFACE.REGISTERED,
    },
    UNREGISTERED: {
      color: VEHICLE_STATUS_COLORS.UNREGISTERED,
      background: VEHICLE_STATUS_SURFACE.UNREGISTERED,
    },
    STOLEN: {
      color: VEHICLE_STATUS_COLORS.STOLEN,
      background: VEHICLE_STATUS_SURFACE.STOLEN,
    },
  },
};

/** Shared Paper `configureFonts` overrides — slightly tighter headings. */
export const typography = {
  displaySmall: { ...IVVSPTheme.fonts.displaySmall, fontWeight: '700' },
  headlineSmall: { ...IVVSPTheme.fonts.headlineSmall, fontWeight: '700' },
  titleLarge: { ...IVVSPTheme.fonts.titleLarge, fontWeight: '700' },
  titleMedium: { ...IVVSPTheme.fonts.titleMedium, fontWeight: '600' },
  labelLarge: { ...IVVSPTheme.fonts.labelLarge, fontWeight: '600' },
};

export default IVVSPTheme;
