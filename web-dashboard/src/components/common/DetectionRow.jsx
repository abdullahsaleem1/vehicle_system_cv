import { SafetyOutlined, WarningOutlined, QuestionCircleOutlined } from '@ant-design/icons';
import { VehicleChip } from '../ui/Tags';
import { useLookups, useNow } from '../../hooks/useData';
import { timeAgo } from '../../utils/format';
import { TONES } from '../../theme';

// One detection event: plate, vehicle attributes, zone / camera, speed, time. Flagged plates are marked red.
const DetectionRow = ({ det, onClick, fresh }) => {
  const { zoneName } = useLookups();
  useNow(3000);
  const flagged = det.watchlistHit || det.clone;
  const unread = !det.plateRead;
  const noPlate = unread && det.plateSeen === false;   // no plate in view (side/rear angle, hidden by a rider)
  const [fg, bg] = TONES[flagged ? 'danger' : noPlate ? 'neutral' : unread ? 'warning' : 'primary'];
  return (
    <div
      className={`pill-row ${fresh ? 'is-new' : ''}`}
      style={{ gridTemplateColumns: `34px minmax(0,1fr) minmax(0,1.5fr) ${det.speed != null ? 'minmax(0,0.6fr) ' : ''}minmax(0,64px)`, cursor: onClick ? 'pointer' : 'default', borderColor: flagged ? 'var(--danger-border)' : undefined }}
      onClick={onClick}
      role={onClick ? 'button' : undefined}
      data-help="One sighting"
      tabIndex={onClick ? 0 : undefined}
      onKeyDown={onClick ? (e) => { if (e.key === 'Enter') onClick(); } : undefined}
    >
      <span className="avatar-dot" style={{ background: bg, color: fg }}>
        {flagged ? <WarningOutlined /> : unread ? <QuestionCircleOutlined /> : <SafetyOutlined />}
      </span>
      <span style={{ minWidth: 0 }}>
        {unread
          ? <><span style={{ color: noPlate ? 'var(--muted)' : 'var(--warning)', fontWeight: 600 }}>{noPlate ? 'No plate in view' : 'Plate unreadable'}</span>{det.reidMatch && <div className="card-sub" style={{ fontSize: 11.5 }}>Re-ID {det.reidMatch} ({det.reidScore}%)</div>}</>
          : <><span className="plate-text">{det.plate}</span><div className="card-sub" style={{ fontSize: 11.5, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{zoneName(det.zoneId)} · {det.cameraId}</div></>}
      </span>
      <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis' }}><VehicleChip color={det.color} type={det.type} name={det.name} /></span>
      {det.speed != null && <span className="hide-xs num" style={{ color: 'var(--muted)', fontSize: 12 }}>{det.speed} km/h</span>}
      <span className="num" style={{ color: 'var(--muted)', textAlign: 'right', fontSize: 12 }}>{timeAgo(det.ts)}</span>
    </div>
  );
};
export default DetectionRow;
