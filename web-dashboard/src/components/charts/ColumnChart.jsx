import { useState } from 'react';
import { COLORS } from '../../theme';

// Column chart with light gridlines and a hover read-out. Used for alert trends and zone traffic.
const ColumnChart = ({ labels, values, max, unit = '', height = 220, width = 440, color = COLORS.primary, ariaLabel = 'Column chart' }) => {
  const [active, setActive] = useState(values.length - 1);
  const W = width;
  const left = 30, right = 6, top = 26, bottom = height - 26;
  const top0 = Math.max(1, Math.ceil(max || Math.max(...values, 1)));
  const step = Math.max(1, Math.ceil(top0 / 4));
  const ticks = Array.from({ length: 5 }, (_, i) => i * step);
  const yMax = ticks[ticks.length - 1];
  const slot = (W - left - right) / labels.length;
  const bw = Math.min(34, slot * 0.56);
  const yOf = (v) => bottom - (v / yMax) * (bottom - top);
  const a = Math.min(active, values.length - 1);

  return (
    <svg viewBox={`0 0 ${W} ${height}`} style={{ width: '100%', display: 'block' }} role="img" aria-label={ariaLabel} onMouseLeave={() => setActive(values.length - 1)}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={left} x2={W - right} y1={yOf(t)} y2={yOf(t)} stroke={t === 0 ? COLORS.borderStrong : COLORS.border} strokeDasharray={t === 0 ? '' : '3 4'} />
          <text x={left - 8} y={yOf(t) + 4} textAnchor="end" fontSize="10.5" fill={COLORS.subtle}>{t}</text>
        </g>
      ))}
      {values.map((v, i) => {
        const x = left + slot * i + slot / 2;
        const on = i === a;
        const y = yOf(v);
        return (
          <g key={`${labels[i]}-${i}`} onMouseEnter={() => setActive(i)} onClick={() => setActive(i)} style={{ cursor: 'pointer' }}>
            <rect x={x - slot / 2} y={top - 20} width={slot} height={bottom - top + 40} fill={on ? COLORS.surface2 : 'transparent'} />
            <rect x={x - bw / 2} y={y} width={bw} height={Math.max(bottom - y, v ? 2 : 0)} rx="4" fill={color} opacity={on ? 1 : 0.78} />
            <text x={x} y={bottom + 17} textAnchor="middle" fontSize="11" fontWeight={on ? 600 : 400} fill={on ? COLORS.text : COLORS.muted}>{labels[i]}</text>
          </g>
        );
      })}
      {(() => {
        const x = left + slot * a + slot / 2;
        const text = `${unit}${values[a]}`;
        const w = Math.max(54, text.length * 6.6 + 16);
        const px = Math.min(Math.max(x - w / 2, left), W - right - w);
        const py = Math.max(yOf(values[a]) - 30, 0);
        return (
          <g pointerEvents="none">
            <rect x={px} y={py} width={w} height="22" rx="5" fill={COLORS.text} />
            <text x={px + w / 2} y={py + 15} textAnchor="middle" fontSize="11.5" fontWeight="600" fill="#fff">{text}</text>
          </g>
        );
      })()}
    </svg>
  );
};

export default ColumnChart;
