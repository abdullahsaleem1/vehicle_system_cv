// Single source of truth for the IVVSP light design system.
// JS components (inline styles, SVG charts, Leaflet) read COLORS; CSS reads the matching custom properties in index.css.
export const COLORS = {
  bg: '#F7F9FC',
  surface: '#FFFFFF',
  surface2: '#F8FAFC',     // table headers, subtle fills
  surface3: '#F1F5F9',     // hover / pressed fills
  border: '#E2E8F0',
  borderStrong: '#CBD5E1',

  primary: '#1D4ED8',
  secondary: '#2563EB',
  primaryHover: '#1E40AF',
  primaryBg: '#EFF6FF',
  primaryBorder: '#BFDBFE',

  text: '#172033',
  text2: '#334155',
  muted: '#64748B',
  subtle: '#94A3B8',

  success: '#15803D',
  successBg: '#F0FDF4',
  successBorder: '#BBF7D0',
  warning: '#B45309',
  warningBg: '#FFFBEB',
  warningBorder: '#FDE68A',
  danger: '#B91C1C',
  dangerBg: '#FEF2F2',
  dangerBorder: '#FECACA',
  purple: '#6D28D9',
  purpleBg: '#F5F3FF',
  purpleBorder: '#DDD6FE',
  neutral: '#475569',
  neutralBg: '#F1F5F9',
  neutralBorder: '#E2E8F0',

  // solid status colours for dots, bars and map markers
  dotSuccess: '#16A34A',
  dotWarning: '#D97706',
  dotDanger: '#DC2626',
};

// Ordered chart palette: blue family first, then distinct accents. Used by Donut and any categorical chart.
export const CHART_PALETTE = ['#1D4ED8', '#60A5FA', '#0F766E', '#7C3AED', '#D97706', '#DB2777', '#64748B'];

// Tone sets for pills, badges and icon tiles: [text, background, border]
export const TONES = {
  primary: [COLORS.primary, COLORS.primaryBg, COLORS.primaryBorder],
  success: [COLORS.success, COLORS.successBg, COLORS.successBorder],
  warning: [COLORS.warning, COLORS.warningBg, COLORS.warningBorder],
  danger: [COLORS.danger, COLORS.dangerBg, COLORS.dangerBorder],
  purple: [COLORS.purple, COLORS.purpleBg, COLORS.purpleBorder],
  neutral: [COLORS.neutral, COLORS.neutralBg, COLORS.neutralBorder],
};

const FONT = "'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif";

export const antdTheme = {
  token: {
    colorPrimary: COLORS.primary,
    colorInfo: COLORS.secondary,
    colorSuccess: COLORS.dotSuccess,
    colorWarning: COLORS.dotWarning,
    colorError: COLORS.dotDanger,
    colorLink: COLORS.secondary,
    colorBgLayout: COLORS.bg,
    colorBgContainer: COLORS.surface,
    colorBgElevated: COLORS.surface,
    colorBorder: COLORS.borderStrong,
    colorBorderSecondary: COLORS.border,
    colorText: COLORS.text,
    colorTextSecondary: COLORS.muted,
    colorTextTertiary: COLORS.subtle,
    colorTextPlaceholder: COLORS.subtle,
    colorFillAlter: COLORS.surface2,
    controlItemBgActive: COLORS.primaryBg,
    borderRadius: 8,
    borderRadiusLG: 10,
    borderRadiusSM: 6,
    controlHeight: 36,
    fontSize: 14,
    fontFamily: FONT,
    boxShadow: '0 1px 2px rgba(16,24,40,0.05)',
    boxShadowSecondary: '0 10px 24px -6px rgba(16,24,40,0.14), 0 2px 6px rgba(16,24,40,0.06)',
  },
  components: {
    Layout: { bodyBg: COLORS.bg, headerBg: COLORS.surface, siderBg: COLORS.surface, headerHeight: 64, headerPadding: '0 24px' },
    Menu: {
      itemBg: 'transparent',
      subMenuItemBg: 'transparent',
      itemColor: COLORS.text2,
      itemHoverColor: COLORS.text,
      itemHoverBg: COLORS.surface3,
      itemSelectedBg: COLORS.primaryBg,
      itemSelectedColor: COLORS.primary,
      itemActiveBg: COLORS.primaryBg,
      groupTitleColor: COLORS.subtle,
      groupTitleFontSize: 11,
      itemBorderRadius: 8,
      itemHeight: 40,
      itemMarginInline: 0,
      iconSize: 16,
      collapsedIconSize: 17,
      activeBarBorderWidth: 0,
    },
    Button: { fontWeight: 500, primaryShadow: 'none', defaultShadow: 'none', dangerShadow: 'none' },
    Table: {
      headerBg: COLORS.surface2,
      headerColor: COLORS.muted,
      headerSplitColor: 'transparent',
      rowHoverBg: '#F8FAFF',
      borderColor: COLORS.border,
      cellPaddingBlockMD: 12,
      headerBorderRadius: 8,
    },
    Card: { headerFontSize: 15 },
    Modal: { titleFontSize: 17 },
    Drawer: { footerPaddingBlock: 12 },
    Tabs: { itemColor: COLORS.muted, itemSelectedColor: COLORS.primary, inkBarColor: COLORS.primary, titleFontSize: 14 },
    Descriptions: { labelBg: COLORS.surface2, titleColor: COLORS.text },
    Steps: { colorPrimary: COLORS.primary },
    Tooltip: { colorBgSpotlight: '#1E293B' },
    Segmented: { itemSelectedBg: COLORS.surface, trackBg: COLORS.surface3 },
    Progress: { remainingColor: COLORS.surface3 },
  },
};
