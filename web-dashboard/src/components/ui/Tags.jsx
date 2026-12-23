import { SEVERITY, ALERT_STATUS_STYLE, CASE_STATUS_STYLE, PRIORITY_STYLE, REPORT_STATUS_STYLE, CAMERA_STATUS_STYLE, colorHex } from '../../data/constants';
import { COLORS } from '../../theme';
import { Pill } from './Card';

const Styled = ({ s, children, dot = true }) => <Pill color={s.color} bg={s.bg} border={s.border} dot={dot}>{children}</Pill>;

export const SeverityTag = ({ severity }) => {
  const s = SEVERITY[severity] || SEVERITY.low;
  return <Styled s={s}>{s.label}</Styled>;
};
export const AlertStatusTag = ({ status }) => <Styled s={ALERT_STATUS_STYLE[status] || ALERT_STATUS_STYLE.Closed}>{status}</Styled>;
export const CaseStatusTag = ({ status }) => <Styled s={CASE_STATUS_STYLE[status] || CASE_STATUS_STYLE.Closed}>{status}</Styled>;
export const PriorityTag = ({ priority }) => <Styled s={PRIORITY_STYLE[priority] || PRIORITY_STYLE.Low} dot={false}>{priority}</Styled>;
export const ReportStatusTag = ({ status }) => <Styled s={REPORT_STATUS_STYLE[status] || REPORT_STATUS_STYLE.Rejected}>{status}</Styled>;
export const CameraStatusTag = ({ status }) => {
  const s = CAMERA_STATUS_STYLE[status] || CAMERA_STATUS_STYLE.offline;
  return <Styled s={s}>{s.label}</Styled>;
};

export const ColorDot = ({ color, size = 12 }) => (
  <span style={{ display: 'inline-block', width: size, height: size, borderRadius: '50%', background: colorHex(color), border: `1px solid ${COLORS.borderStrong}`, flex: 'none' }} />
);
// vehicle attributes (FR-17): colour swatch + colour name + body type
// name: make and model, when the camera recognised them
export const VehicleChip = ({ color, type, name }) => (
  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 7, fontSize: 12.5, color: COLORS.text2, whiteSpace: 'nowrap' }}>
    <ColorDot color={color} />{color === 'Unknown' ? 'Colour not read' : color} <span style={{ color: COLORS.subtle }}>·</span> {name || type}
  </span>
);
export const ConfidenceBar = ({ value }) => {
  const pct = Math.round(value * 100);
  const c = pct >= 90 ? COLORS.dotSuccess : pct >= 80 ? COLORS.secondary : COLORS.dotWarning;
  return (
    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minWidth: 92 }}>
      <span style={{ flex: 1, height: 6, borderRadius: 4, background: COLORS.surface3, overflow: 'hidden', minWidth: 46 }}>
        <span style={{ display: 'block', width: `${pct}%`, height: '100%', background: c, borderRadius: 4 }} />
      </span>
      <span style={{ fontSize: 12, color: COLORS.text2, fontVariantNumeric: 'tabular-nums', fontWeight: 500 }}>{pct}%</span>
    </span>
  );
};
