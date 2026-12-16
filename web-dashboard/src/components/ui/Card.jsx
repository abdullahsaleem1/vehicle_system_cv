// Shared layout primitives for every module: panels, card headers, stat cards, pills, empty states and page headers.
import { ArrowRightOutlined } from '@ant-design/icons';
import { useCountUp } from '../../hooks/useData';
import { TONES } from '../../theme';

export const Card = ({ children, style, className = '', padding = 20, ...rest }) => (
  <div className={`panel ${className}`} style={{ padding, height: '100%', ...style }} {...rest}>{children}</div>
);

export const CardHead = ({ icon, title, right, sub, style }) => (
  <div style={{ marginBottom: 14, ...style }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
      <span className="card-title" style={{ display: 'flex', alignItems: 'center', gap: 10, minWidth: 0 }}>
        {icon && <span className="icon-title">{icon}</span>}{title}
      </span>
      {right}
    </div>
    {sub && <p className="card-sub" style={{ marginTop: 6 }}>{sub}</p>}
  </div>
);

export const ViewAll = ({ children = 'View all', onClick }) => (
  <button type="button" className="view-all" onClick={onClick}>
    {children}<ArrowRightOutlined style={{ fontSize: 11 }} />
  </button>
);

// KPI tile: label, animated value, optional suffix ("/ 12"), hint line and tone for the icon.
export const StatCard = ({ title, value, suffix, icon, hint, tone = 'primary', onClick, hintTone }) => {
  const animated = useCountUp(typeof value === 'number' ? value : 0);
  const [fg, bg] = TONES[tone] || TONES.primary;
  return (
    <div className={`panel stat-card ${onClick ? 'hoverable clickable' : ''}`} onClick={onClick}
      role={onClick ? 'button' : undefined} tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter') onClick(); } : undefined}>
      <div className="stat-top">
        <span className="stat-label">{title}</span>
        {icon && <span className="icon-title" style={{ color: fg, background: bg }}>{icon}</span>}
      </div>
      <div className="stat-value">
        {typeof value === 'number' ? animated.toLocaleString() : value}
        {suffix && <span style={{ fontSize: 15, fontWeight: 500, color: 'var(--muted)', marginLeft: 4 }}>{suffix}</span>}
      </div>
      {hint && <div className="stat-hint" style={hintTone ? { color: TONES[hintTone]?.[0] } : undefined}>{hint}</div>}
    </div>
  );
};

// Pill: either explicit colours or a named tone (primary, success, warning, danger, purple, neutral)
export const Pill = ({ color, bg, border, tone, children, style, dot }) => {
  const t = tone ? TONES[tone] : null;
  const fg = t ? t[0] : color;
  return (
    <span className="tag" style={{ color: fg, background: t ? t[1] : bg, borderColor: t ? t[2] : border || 'transparent', ...style }}>
      {dot && <span className="dot" style={{ width: 6, height: 6, background: fg }} />}
      {children}
    </span>
  );
};

export const EmptyState = ({ title = 'Nothing here yet', sub, icon }) => (
  <div style={{ textAlign: 'center', padding: '32px 12px', color: 'var(--muted)' }}>
    {icon && <div style={{ fontSize: 26, color: 'var(--subtle)', marginBottom: 8 }}>{icon}</div>}
    <div style={{ fontSize: 14, color: 'var(--text-2)', fontWeight: 500, marginBottom: 4 }}>{title}</div>
    {sub && <div style={{ fontSize: 12.5 }}>{sub}</div>}
  </div>
);

export const PageTop = ({ title, sub, right }) => (
  <div className="page-head">
    <div style={{ minWidth: 0 }}>
      <h2>{title}</h2>
      {sub && <div className="page-sub">{sub}</div>}
    </div>
    {right && <div className="page-actions">{right}</div>}
  </div>
);

// Row of clickable counters above a table (Alerts, Cases, Reports). items: [{ key, label, value, color }]
export const StatusStrip = ({ items, active, onSelect }) => (
  <div className="status-strip">
    {items.map((i) => (
      <div key={i.key} className={`panel hoverable status-chip ${active === i.key ? 'is-active' : ''}`} onClick={() => onSelect?.(i.key)} role="button" tabIndex={0}
        onKeyDown={(e) => { if (e.key === 'Enter') onSelect?.(i.key); }}>
        <span className="label"><span className="dot" style={{ background: i.color }} />{i.label}</span>
        <span className="value" style={{ color: 'var(--text)' }}>{i.value}</span>
      </div>
    ))}
  </div>
);
