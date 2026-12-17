/**
 * IVVSP Citizen — design tokens.
 *
 * FR-10 / NFR-04: vehicle status must be distinguishable at a glance.
 * Colour is NEVER the sole carrier of meaning. Every status entry also
 * defines an icon glyph and a text label so the indicator survives
 * colour-blindness and greyscale printing.
 *
 * This is plain JavaScript, not TypeScript — do not add `as const` or other
 * type-level syntax here. These are `.js` files, so Babel parses them with the
 * Flow preset and TypeScript-only syntax is a hard parse error, not a warning.
 */

/** Base palette. */
export const palette = {
  // Brand blue — IVVSP primary.
  blue900: '#003A9E',
  blue800: '#0050C8',
  blue700: '#005FE8',
  blue600: '#006CFD',
  blue500: '#3D8BFF',
  blue300: '#9CC4FF',
  blue200: '#C9DDFF',
  blue100: '#E7F0FF',
  blue50: '#EEF5FF',

  green900: '#0A3D16',
  green800: '#0E5138',
  green700: '#2E5A3C',
  green600: '#16A34A',
  green100: '#E5F6E6',
  amber700: '#7A4600',
  amber600: '#B26A00',
  amber100: '#FDF0DC',
  red700: '#A31420',
  red600: '#E71E30',
  red100: '#FEF0F0',

  slate900: '#0B1220',
  slate700: '#333F4B',
  slate500: '#63686C',
  slate300: '#8E97A8',
  slate200: '#E1E5E6',
  slate100: '#F1F3F7',
  slate50: '#F5F5F5',
  white: '#FFFFFF',
};

/**
 * Surfaces for the rounded-square icon tiles that sit on the tinted cards.
 *
 * The tile is the accent colour at low alpha over the card tint, which is
 * how the reference renders it: the card is a flat pale tint and the tile is
 * exactly one step stronger, so the glyph has a plate to stand on without
 * introducing a second hard edge.
 */
export const TILE_SURFACE = {
  blue: 'rgba(0, 108, 253, 0.12)',
  red: 'rgba(231, 30, 48, 0.12)',
  green: 'rgba(22, 163, 74, 0.12)',
  amber: 'rgba(178, 106, 0, 0.12)',
};

/**
 * Semantic vehicle status tokens (FR-10).
 * `REGISTERED` = green, `UNREGISTERED` = amber, `STOLEN` = red.
 */
export const VEHICLE_STATUS_COLORS = {
  REGISTERED: palette.green600,
  UNREGISTERED: palette.amber600,
  STOLEN: palette.red600,
};

export const VEHICLE_STATUS_SURFACE = {
  REGISTERED: palette.green100,
  UNREGISTERED: palette.amber100,
  STOLEN: palette.red100,
};

/** Icon + label paired with each colour so status is never colour-only. */
export const VEHICLE_STATUS_META = {
  REGISTERED: {
    label: 'Registered',
    // `statusText` is what the big result card prints after "Status:".
    // It is deliberately terser than `label` — the card already says
    // "Status:", so the word has to read on its own.
    statusText: 'Clear',
    icon: 'shield-check',
    color: VEHICLE_STATUS_COLORS.REGISTERED,
    // The banner prints its copy on a pale tint, so the words use deeper
    // tones than the glyph: `text` for the headline, `subText` for the
    // explanation underneath it.
    text: palette.green900,
    subText: palette.green700,
    surface: VEHICLE_STATUS_SURFACE.REGISTERED,
    headline: 'Plate is valid',
    description: 'No watchlist hits found',
    footnote: 'This vehicle is not found in any watchlist or alert database.',
  },
  UNREGISTERED: {
    label: 'Unregistered',
    statusText: 'Unregistered',
    icon: 'alert-circle',
    color: VEHICLE_STATUS_COLORS.UNREGISTERED,
    text: palette.amber700,
    subText: palette.amber600,
    surface: VEHICLE_STATUS_SURFACE.UNREGISTERED,
    headline: 'No registration found',
    description:
      'No active registration record was found for this plate. Treat it with caution and verify the documents before proceeding.',
    footnote:
      'No registration record could be matched to this plate. Verify the documents before proceeding.',
  },
  STOLEN: {
    label: 'Stolen',
    statusText: 'Stolen',
    icon: 'shield-alert',
    color: VEHICLE_STATUS_COLORS.STOLEN,
    text: palette.red700,
    subText: palette.red600,
    surface: VEHICLE_STATUS_SURFACE.STOLEN,
    headline: 'Reported stolen',
    description:
      'This plate has been reported stolen and is on the IVVSP watchlist. Do not buy or accept this vehicle.',
    footnote:
      'This vehicle is on the IVVSP watchlist. Do not approach it — report it to the police.',
  },
};

/** Report / complaint workflow status (FR-11, FR-12, FR-13, FR-15). */
export const WORKFLOW_STATUS_META = {
  SUBMITTED: { label: 'Submitted', color: palette.blue600, surface: palette.blue100 },
  UNDER_REVIEW: { label: 'Under Review', color: palette.amber600, surface: palette.amber100 },
  RESOLVED: { label: 'Resolved', color: palette.green600, surface: palette.green100 },
  REJECTED: { label: 'Rejected', color: palette.red600, surface: palette.red100 },
};

/** Advisory severity (FR-11). */
export const SEVERITY_META = {
  LOW: { label: 'Low', color: palette.slate500, surface: palette.slate100 },
  MEDIUM: { label: 'Medium', color: palette.blue600, surface: palette.blue100 },
  HIGH: { label: 'High', color: palette.amber600, surface: palette.amber100 },
  CRITICAL: { label: 'Critical', color: palette.red600, surface: palette.red100 },
};

/** Traffic complaint categories (FR-15). */
export const COMPLAINT_CATEGORIES = [
  { value: 'RECKLESS_DRIVING', label: 'Reckless Driving', icon: 'speedometer' },
  { value: 'ILLEGAL_PARKING', label: 'Illegal Parking', icon: 'parking' },
  { value: 'SIGNAL_VIOLATION', label: 'Signal Violation', icon: 'traffic-light' },
  { value: 'ROAD_HAZARD', label: 'Road Hazard', icon: 'road-variant' },
];

/** Cities + zones used by the FR-11 filters. */
export const CITIES = [
  { code: 'LHE', label: 'Lahore' },
  { code: 'KHI', label: 'Karachi' },
  { code: 'ISB', label: 'Islamabad' },
  { code: 'RWP', label: 'Rawalpindi' },
  { code: 'FSD', label: 'Faisalabad' },
  { code: 'MUL', label: 'Multan' },
  { code: 'PSH', label: 'Peshawar' },
  { code: 'QTM', label: 'Quetta' },
];

export const ZONES_BY_CITY = {
  KHI: ['Gulshan-e-Iqbal', 'DHA Phase 6', 'North Nazimabad', 'Korangi', 'Malir'],
  // Lahore: the IVVSP zones that have cameras (names must match the server's zones)
  LHE: ['Gulberg', 'Model Town & Kalma Chowk', 'DHA & Cantt', 'Mall Road & Old City', 'Johar Town & Thokar'],
  ISB: ['F-7 Markaz', 'F-10 Markaz', 'Blue Area', 'DHA Phase 2'],
  RWP: ['Bahria Town Phase 4', 'Satellite Town', 'PWD', 'Bahria Town Phase 7'],
  FSD: ['Madina Town', 'D Ground', 'Jaranwala Road'],
  MUL: ['Cantt', 'Shah Rukn-e-Alam', 'Multan Cantt'],
  PSH: ['University Town', 'Hayatabad', 'Khyber Road'],
  QTM: ['Jinnah Road', 'Askari Ville', 'Zarghoon Road'],
};

/** Radius + spacing scale. */
export const spacing = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
  xxl: 32,
};

export const radius = {
  sm: 8,
  md: 12,
  lg: 16,
  pill: 999,
};
