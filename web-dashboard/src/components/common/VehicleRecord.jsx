import { Pill } from '../ui/Card';
import { VehicleChip } from '../ui/Tags';

const STATUS = { registered: ['Registered', 'success'], unregistered: ['Not registered', 'warning'], reported_stolen: ['Reported stolen', 'danger'] };
const title = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);

// The plate's registration record. The registry is invented data, and every place that shows it must say so.
const VehicleRecord = ({ registry }) => (
  <div className="panel" style={{ padding: 12, fontSize: 13 }}>
    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, marginBottom: 8, flexWrap: 'wrap' }}>
      <b style={{ color: 'var(--text)' }}>Registration record</b><Pill tone="neutral">Demo registry data</Pill>
    </div>
    {registry ? (
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <span>{registry.make} {registry.model} {registry.year}</span><VehicleChip color={title(registry.color)} type={registry.body_type} />
        <Pill tone={STATUS[registry.status][1]}>{STATUS[registry.status][0]}</Pill><span className="card-sub">{registry.province}</span>
      </div>
    ) : <span className="card-sub">This plate is not in the registry.</span>}
  </div>
);
export default VehicleRecord;
