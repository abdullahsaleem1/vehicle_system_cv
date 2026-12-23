import { useMemo, useState } from 'react';
import { Row, Col, Input, Alert, Timeline, Empty, Button } from 'antd';
import { SearchOutlined, CarOutlined, NodeIndexOutlined, HistoryOutlined, PlusOutlined } from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import { VehicleChip } from '../../components/ui/Tags';
import { PathMap } from '../../components/maps/Maps';
import { useScoped, useLookups, useAction } from '../../hooks/useData';
import { watchlistService } from '../../services/dataService';
import useDataStore from '../../store/dataStore';
import { inReach } from '../../utils/access';
import { fmtDateTime, timeAgo, normalizePlate } from '../../utils/format';

// Demo mode only (TrackVehicle.jsx asks the server). FR-17 / FR-18: follow a vehicle across the camera network using plate + Re-ID appearance matching.
const VehicleTracking = () => {
  const [params, setParams] = useSearchParams();
  const { detections, cameras, user } = useScoped();
  const watchlist = useDataStore((s) => s.watchlist);
  const alerts = useDataStore((s) => s.alerts);
  const [run, busy] = useAction();
  const { zoneName } = useLookups();
  const term = params.get('q') || '';          // the URL is the source of truth, so links from other pages work
  const [draft, setDraft] = useState(null);    // text being typed, before pressing Track
  const q = draft ?? term;
  const setQ = setDraft;

  const known = useMemo(() => [...new Set(detections.filter((d) => d.plate).map((d) => d.plate))].slice(0, 12), [detections]);
  const t = normalizePlate(term).replace(/-$/, '');
  const hits = useMemo(() => (t ? detections.filter((d) => (d.plate && d.plate.includes(t)) || d.reid === t || d.reidMatch === t) : []), [detections, t]);
  // group by exact plate: show the best matching vehicle
  const plate = hits.find((d) => d.plate)?.plate || hits[0]?.reidMatch || null;
  const sightings = plate ? detections.filter((d) => d.plate === plate || d.reidMatch === plate).sort((a, b) => a.ts - b.ts) : [];
  const camById = Object.fromEntries(cameras.map((c) => [c.id, c]));
  const latest = sightings[sightings.length - 1];

  // clone analysis: attribute mismatch, or the same plate in different zones within a short window
  const combos = [...new Set(sightings.filter((s) => s.plateRead).map((s) => `${s.color} ${s.type}`))];
  const impossible = sightings.some((s, i) => i > 0 && s.zoneId !== sightings[i - 1].zoneId && s.ts - sightings[i - 1].ts < 8 * 60000);
  const cloneSuspect = combos.length > 1 || sightings.some((s) => s.clone) || impossible;
  const onWatch = plate && watchlist.find((w) => w.plate === plate && w.status === 'Active');
  const plateAlerts = plate ? alerts.filter((a) => a.plate === plate && inReach(user, a.zoneId)) : [];
  const points = sightings.map((s) => ({ id: s.id, lat: camById[s.cameraId]?.lat, lng: camById[s.cameraId]?.lng, label: `${s.cameraId} · ${fmtDateTime(s.ts)}` })).filter((p) => p.lat != null);

  const search = (v) => { setDraft(null); setParams(v ? { q: v } : {}); };

  return (
    <div>
      <PageTop title="Vehicle Tracking" sub="Search a plate or Re-ID track to see every sighting, the route between cameras, its vehicle attributes and whether it looks cloned." />
      <Card style={{ marginBottom: 16, height: 'auto' }}>
        <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <Input size="large" allowClear prefix={<SearchOutlined style={{ color: 'var(--subtle)' }} />} placeholder="Plate (LHR-1234) or Re-ID (RID-0007)" value={q} onChange={(e) => setQ(e.target.value)} onPressEnter={() => search(q)} style={{ maxWidth: 380 }} />
          <Button type="primary" size="large" onClick={() => search(q)}>Track vehicle</Button>
        </div>
        <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="card-sub">Recently seen:</span>
          {known.map((p) => <button type="button" key={p} className="tag mono" style={{ cursor: 'pointer', background: 'var(--surface)', borderColor: 'var(--border)', color: 'var(--text-2)', font: 'inherit', fontSize: 12, fontWeight: 600 }} onClick={() => { setQ(p); search(p); }}>{p}</button>)}
        </div>
        {user.role !== 'super_admin' && <div className="card-sub" style={{ marginTop: 10 }}>Showing sightings in your zones only. Movements in other zones are visible to the super administrator.</div>}
      </Card>

      {!term && <Card><Empty description="Enter a plate or Re-ID above to start tracking" /></Card>}
      {term && !sightings.length && <Card><Empty description={`No sightings of "${term}" in your scope`} /></Card>}

      {sightings.length > 0 && (
        <Row gutter={[16, 16]}>
          <Col xs={24} xl={9}>
            <Card>
              <CardHead icon={<CarOutlined />} title="Vehicle Profile" />
              <div style={{ textAlign: 'center', margin: '8px 0 16px' }}><PlateBadge plate={plate} size={0.85} /></div>
              <div style={{ display: 'grid', gap: 10, fontSize: 13 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">Vehicle</span><VehicleChip color={latest.color} type={latest.type} name={latest.name} /></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">Re-ID track</span><span className="mono">{latest.reid}</span></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">Sightings</span><b style={{ color: 'var(--text)' }}>{sightings.length}</b></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">First / last seen</span><span>{timeAgo(sightings[0].ts)} / {timeAgo(latest.ts)}</span></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">Cameras</span><span>{new Set(sightings.map((s) => s.cameraId)).size}</span></div>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">Related alerts</span><span>{plateAlerts.length}</span></div>
              </div>
              <div style={{ marginTop: 16, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                {onWatch ? <Pill tone="danger" dot>On watchlist · {onWatch.reason}</Pill> : <Pill tone="success" dot>Not on watchlist</Pill>}
                {cloneSuspect && <Pill tone="warning" dot>Possible clone</Pill>}
              </div>
              {!onWatch && user.permissions?.watchlist && <Button style={{ marginTop: 14 }} icon={<PlusOutlined />} loading={!!busy} onClick={() => run(() => watchlistService.add({ plate, reason: 'Suspect', notes: 'Added from Vehicle Tracking' }), { success: 'Added to watchlist' })}>Add to watchlist</Button>}
              {cloneSuspect && (
                <Alert style={{ marginTop: 16 }} type="warning" showIcon title="Clone analysis"
                  description={<>{combos.length > 1 && <div>Seen with different attributes: {combos.join(' vs ')}.</div>}{impossible && <div>Appeared in two zones within 8 minutes.</div>}<div>Verify against the registry before acting.</div></>} />
              )}
            </Card>
          </Col>
          <Col xs={24} xl={15}>
            <Card style={{ marginBottom: 16, height: 'auto' }}>
              <CardHead icon={<NodeIndexOutlined />} title="Travel Path" sub="Oldest to newest. Larger marker = latest position." />
              {points.length ? <PathMap points={points} height={300} /> : <Empty description="No camera coordinates available" />}
            </Card>
            <Card style={{ height: 'auto' }}>
              <CardHead icon={<HistoryOutlined />} title="Sighting History" />
              <Timeline style={{ marginTop: 6, maxHeight: 340, overflowY: 'auto', paddingTop: 6 }} items={[...sightings].reverse().slice(0, 25).map((s) => ({
                color: s.watchlistHit || s.clone ? 'red' : 'blue',
                content: <div style={{ fontSize: 13 }}><b style={{ color: 'var(--text)' }}>{s.cameraId}</b> · {zoneName(s.zoneId)} <span className="card-sub">· {s.speed} km/h {s.direction}</span><div className="card-sub" style={{ fontSize: 11.5 }}>{fmtDateTime(s.ts)} · <VehicleChip color={s.color} type={s.type} name={s.name} /> · {Math.round(s.confidence * 100)}% {!s.plateRead && '· matched by Re-ID'}</div></div>,
              }))} />
            </Card>
          </Col>
        </Row>
      )}
    </div>
  );
};

export default VehicleTracking;
