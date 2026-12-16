import { COLORS, CHART_PALETTE } from '../../theme';

// Ring chart with legend (vehicle body-type distribution).
const Donut = ({ items, centerLabel = 'detections' }) => {
  const total = items.reduce((a, b) => a + b.value, 0);
  const r = 46, c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 24, flexWrap: 'wrap', justifyContent: 'center' }}>
      <svg viewBox="0 0 120 120" width="148" height="148" role="img" aria-label="Vehicle type distribution">
        <circle cx="60" cy="60" r={r} fill="none" stroke={COLORS.surface3} strokeWidth="13" />
        {total > 0 && items.map((it, i) => {
          const len = (it.value / total) * c;
          const el = (
            <circle key={it.name} cx="60" cy="60" r={r} fill="none" stroke={CHART_PALETTE[i % CHART_PALETTE.length]} strokeWidth="13"
              strokeDasharray={`${Math.max(len - 1.2, 0)} ${c}`} strokeDashoffset={-acc} transform="rotate(-90 60 60)" />
          );
          acc += len;
          return el;
        })}
        <text x="60" y="59" textAnchor="middle" fontSize="20" fontWeight="600" fill={COLORS.text}>{total}</text>
        <text x="60" y="73" textAnchor="middle" fontSize="8.5" fill={COLORS.muted}>{centerLabel}</text>
      </svg>
      <div style={{ display: 'grid', gap: 7, fontSize: 13 }}>
        {items.map((it, i) => (
          <div key={it.name} style={{ display: 'flex', alignItems: 'center', gap: 8, color: COLORS.text2 }}>
            <span style={{ width: 10, height: 10, borderRadius: 3, background: CHART_PALETTE[i % CHART_PALETTE.length], flex: 'none' }} />
            <span style={{ minWidth: 84 }}>{it.name}</span>
            <span style={{ color: COLORS.text, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{total ? Math.round((it.value / total) * 100) : 0}%</span>
          </div>
        ))}
      </div>
    </div>
  );
};
export default Donut;
