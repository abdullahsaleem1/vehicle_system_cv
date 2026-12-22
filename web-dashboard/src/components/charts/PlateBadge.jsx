// Number-plate graphic (Pakistani format) used for the latest detection and in drawers.
const PlateBadge = ({ plate, size = 1 }) => (
  <div style={{
    display: 'inline-flex', flexDirection: 'column', alignItems: 'center',
    padding: `${6 * size}px ${20 * size}px ${8 * size}px`,
    borderRadius: 8 * size, background: '#FFFFFF',
    border: `${2.5 * size}px solid #172033`,
    boxShadow: '0 1px 2px rgba(16,24,40,0.06), 0 4px 10px -2px rgba(16,24,40,0.10)',
  }}>
    <span style={{ fontSize: 9 * size, letterSpacing: 2.5 * size, fontWeight: 700, color: '#15803D' }}>PAKISTAN</span>
    <span style={{ fontFamily: "ui-monospace, 'Courier New', monospace", fontWeight: 800, fontSize: 36 * size, letterSpacing: 3 * size, color: '#172033', lineHeight: 1.1, whiteSpace: 'nowrap' }}>
      {plate}
    </span>
  </div>
);

export default PlateBadge;
