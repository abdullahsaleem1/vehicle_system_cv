import { useEffect, useState } from 'react';
import { Drawer, Descriptions, Button, Timeline, Space, Spin } from 'antd';
import { AimOutlined, PlusOutlined } from '@ant-design/icons';
import { useNavigate } from 'react-router-dom';
import PlateBadge from '../charts/PlateBadge';
import { VehicleChip, ConfidenceBar } from '../ui/Tags';
import { Pill } from '../ui/Card';
import useDataStore from '../../store/dataStore';
import { watchlistService, reidService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import useAuthStore from '../../store/authStore';
import { useLookups, useAction } from '../../hooks/useData';
import { fmtDateTime } from '../../utils/format';
import { ROLE_BASE } from '../../data/constants';
import PlateCorrection from './PlateCorrection';
import { can, inReach } from '../../utils/access';
import { USE_MOCK_DATA } from '../../config';

// API mode: appearance matches from the Re-ID embedding search (FR-18), across cameras, last 30 days.
const useReidMatches = (det) => {
  const [state, setState] = useState({ forId: null, items: [] });
  useEffect(() => {
    if (!det || USE_MOCK_DATA) return undefined;
    let alive = true;
    reidService.similar(det.id).then((items) => alive && setState({ forId: det.id, items }))
      .catch(() => alive && setState({ forId: det.id, items: [] }));
    return () => { alive = false; };
  }, [det]);
  // results belong to one detection: until they arrive for this one, it is loading
  return state.forId === det?.id ? { loading: false, items: state.items } : { loading: true, items: [] };
};

// Full detail of one detection including the Re-ID travel path across cameras (FR-17 / FR-18).
const DetectionDrawer = ({ det: opened, onClose }) => {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const detections = useDataStore((s) => s.detections);
  const det = (opened && detections.find((d) => d.id === opened.id)) || opened;   // follows a plate correction
  const watchlist = useDataStore((s) => s.watchlist);
  const { zoneName, camName } = useLookups();
  const [run, busy] = useAction();
  const reid = useReidMatches(det);
  if (!det) return null;
  const perms = user?.permissions || {};
  const base = ROLE_BASE[user?.role];
  const inScope = (d) => inReach(user, d.zoneId);
  const path = USE_MOCK_DATA
    ? detections
      .filter((d) => inScope(d) && (d.reid === det.reid || (det.plate && d.plate === det.plate) || (det.reidMatch && d.plate === det.reidMatch)))
      .sort((a, b) => b.ts - a.ts).slice(0, 8)
    : [det, ...reid.items].sort((a, b) => b.ts - a.ts);
  const plate = det.plate || det.reidMatch;
  const onWatch = watchlist.some((w) => w.plate === plate && w.status === 'Active');

  return (
    <Drawer open={!!det} onClose={onClose} size={480} title="Detection details" destroyOnHidden>
      {det.snapshot && (
        <div style={{ display: 'flex', gap: 8, marginBottom: 14 }}>
          <img src={mediaUrl(det.snapshot)} alt="Vehicle snapshot" style={{ flex: 1, minWidth: 0, maxHeight: 220, objectFit: 'contain', borderRadius: 6, background: '#0F172A' }} />
          {det.plateCrop && <img src={mediaUrl(det.plateCrop)} alt="Number plate" style={{ width: 120, objectFit: 'contain', alignSelf: 'center', borderRadius: 4, border: '1px solid var(--border)' }} />}
        </div>
      )}
      <div style={{ textAlign: 'center', marginBottom: 18 }}>
        {det.plate ? <PlateBadge plate={det.plate} size={0.85} /> : (det.plateSeen === false ? <Pill tone="neutral">No plate in view</Pill> : <Pill tone="warning">Plate unreadable</Pill>)}
        <div style={{ marginTop: 12, display: 'flex', gap: 8, justifyContent: 'center', flexWrap: 'wrap' }}>
          {det.watchlistHit && <Pill tone="danger" dot>Watchlist hit</Pill>}
          {det.clone && <Pill tone="danger" dot>Possible clone</Pill>}
          {det.lowLight && <Pill tone="neutral">Low-light capture</Pill>}
          {det.correctedAt && <Pill tone="primary">Plate typed by staff{det.plateAsRead ? `, camera read ${det.plateAsRead}` : ''}</Pill>}
          {det.cached && <Pill tone="primary">Synced from edge cache</Pill>}
        </div>
        {!USE_MOCK_DATA && can(user, 'plates.correct') && <PlateCorrection key={det.id} det={det} />}
      </div>
      <Descriptions column={1} size="small" bordered styles={{ label: { width: 150 } }}>
        <Descriptions.Item label="Detected">{fmtDateTime(det.ts)}</Descriptions.Item>
        <Descriptions.Item label="Zone">{zoneName(det.zoneId)}</Descriptions.Item>
        <Descriptions.Item label="Camera">{det.cameraId} · {det.cameraName || camName(det.cameraId)}</Descriptions.Item>
        <Descriptions.Item label="Vehicle"><VehicleChip color={det.color} type={det.type} name={det.name} /></Descriptions.Item>
        {det.name && <Descriptions.Item label="Body type">{det.type}</Descriptions.Item>}
        {det.name && <Descriptions.Item label="Model confidence"><ConfidenceBar value={det.nameConfidence} /></Descriptions.Item>}
        <Descriptions.Item label="Plate confidence">{det.plateRead ? <ConfidenceBar value={det.confidence} /> : 'No plate read'}</Descriptions.Item>
        {det.speed != null && <Descriptions.Item label="Speed / direction">{det.speed} km/h · {det.direction}</Descriptions.Item>}
        {det.reid && <Descriptions.Item label="Re-ID track">{det.reid}</Descriptions.Item>}
        {det.reidMatch && <Descriptions.Item label="Re-ID match">{det.reidMatch} ({det.reidScore}% similarity)</Descriptions.Item>}
        {USE_MOCK_DATA && <Descriptions.Item label="Alert">{det.alertId || 'None raised'}</Descriptions.Item>}
      </Descriptions>

      <div className="card-title" style={{ fontSize: 14, margin: '22px 0 12px' }}>
        {USE_MOCK_DATA ? 'Cross-camera path (Re-ID)' : 'Vehicles that look the same (Re-ID)'}
      </div>
      {!USE_MOCK_DATA && reid.loading ? <Spin size="small" /> : path.length <= 1 ? (
        <div className="card-sub">{USE_MOCK_DATA ? 'Only one sighting recorded so far.' : 'No other sighting looks like this vehicle within 30 days.'}</div>
      ) : (
        <Timeline items={path.map((d) => ({
          color: d.id === det.id ? 'blue' : 'gray',
          content: (
            <div style={{ fontSize: 12.5 }}>
              <b>{d.cameraId}</b> · {zoneName(d.zoneId)}{d.plate ? ` · ${d.plate}` : ''}
              {d.similarity != null && <> · <b>{Math.round(d.similarity * 100)}%</b> similar</>}
              {d.id === det.id && <> · this detection</>}
              <div className="card-sub">{fmtDateTime(d.ts)}</div>
            </div>
          ),
        }))} />
      )}

      <Space style={{ marginTop: 18 }} wrap>
        {perms['vehicle-tracking'] && plate && <Button type="primary" icon={<AimOutlined />} onClick={() => navigate(`${base}/vehicle-tracking?q=${plate}`)}>Open in Vehicle Tracking</Button>}
        {perms.watchlist && plate && !onWatch && (
          <Button icon={<PlusOutlined />} loading={!!busy} onClick={() => run(() => watchlistService.add({ plate, reason: 'Suspect', notes: `Added from a detection on ${fmtDateTime(det.ts)}` }), { success: `${plate} added to the watchlist` })}>Add to watchlist</Button>
        )}
      </Space>
    </Drawer>
  );
};
export default DetectionDrawer;
