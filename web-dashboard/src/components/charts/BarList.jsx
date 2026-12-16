import { COLORS } from '../../theme';

// Horizontal bars with labels, used for zone activity and vehicle attribute breakdowns.
const BarList = ({ items, colorFor, max }) => {
  const top = max || Math.max(1, ...items.map((i) => i.value));
  if (!items.length) return <div className="card-sub">No data yet</div>;
  return (
    <div style={{ display: 'grid', gap: 12 }}>
      {items.map((i) => (
        <div key={i.name}>
          <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 13, marginBottom: 5, color: COLORS.text2 }}>
            <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, minWidth: 0 }}>
              {i.swatch && <span style={{ width: 10, height: 10, borderRadius: '50%', background: i.swatch, border: `1px solid ${COLORS.borderStrong}`, flex: 'none' }} />}
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{i.name}</span>
            </span>
            <span style={{ color: COLORS.text, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>{i.value}</span>
          </div>
          <div style={{ height: 8, borderRadius: 4, background: COLORS.surface3, overflow: 'hidden' }}>
            <div style={{ width: `${(i.value / top) * 100}%`, height: '100%', borderRadius: 4, background: colorFor ? colorFor(i) : COLORS.primary, transition: 'width .5s ease' }} />
          </div>
        </div>
      ))}
    </div>
  );
};
export default BarList;
