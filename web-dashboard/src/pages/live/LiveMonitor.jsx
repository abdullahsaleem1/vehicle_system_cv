import { useEffect, useMemo, useState } from 'react';
import { Row, Col, Select, Input, Switch, Button, Alert, Tooltip, Empty } from 'antd';
import { USE_MOCK_REALTIME } from '../../config';
import { PauseCircleOutlined, PlayCircleOutlined, DisconnectOutlined, SearchOutlined, CloudSyncOutlined, VideoCameraOutlined, ThunderboltOutlined } from '@ant-design/icons';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import DetectionRow from '../../components/common/DetectionRow';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import { useScoped, useNow, useLookups, useRate } from '../../hooks/useData';
import { useRealtime, simulateDrop } from '../../services/realtime';
import { cameraService } from '../../services/dataService';
import { colorHex } from '../../data/constants';

const hashPos = (id) => { let h = 0; for (let i = 0; i < id.length; i++) h = (h * 31 + id.charCodeAt(i)) >>> 0; return h; };

// Camera view. With a running vision worker (API mode) the tile shows its annotated MJPEG stream; otherwise a drawn
// road with a bounding box that appears when the camera reports a detection.
const CameraTile = ({ cam, last, now, onClick }) => {
  const [videoUrl, setVideoUrl] = useState(null);
  useEffect(() => {
    if (!cam.previewPort) return undefined;
    let current = true;
    cameraService.previewUrl(cam.id).then((url) => { if (current) setVideoUrl(url); }).catch(() => null);
    return () => { current = false; };
  }, [cam.id, cam.previewPort]);
  const { zoneName } = useLookups();
  const fresh = last && now - last.ts < 6000;
  const h = last ? hashPos(last.id) : 0;
  const left = 18 + (h % 40), width = 24 + (h % 12), top = 38 + ((h >> 3) % 16);
  const offline = cam.status === 'offline';
  const flagged = last && (last.watchlistHit || last.clone);
  const video = cam.previewPort && !offline && videoUrl;
  return (
    <div className="cam-tile" style={{ opacity: offline ? 0.75 : 1, cursor: last ? 'pointer' : 'default' }} onClick={() => last && onClick(last)}>
      {video ? (
        <img src={videoUrl} alt={`Live view: ${cam.name}`} onError={() => setVideoUrl(null)}
          style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover' }} />
      ) : (
        <>
          <div className="road" style={offline ? { background: '#0F172A' } : undefined} />
          {!offline && <div className="lane" />}
        </>
      )}
      {fresh && !video && (
        <div className={`bbox ${flagged ? 'flag' : ''}`} style={{ left: `${left}%`, top: `${top}%`, width: `${width}%`, height: '26%', background: `${colorHex(last.color)}22` }}>
          <span style={{ position: 'absolute', top: -19, left: -2, background: flagged ? '#DC2626' : '#2563EB', color: '#fff', fontSize: 10, fontWeight: 700, padding: '1px 6px', borderRadius: 3, whiteSpace: 'nowrap' }}>
            {last.plate || (last.plateSeen === false ? 'no plate in view' : 'unreadable')} · {Math.round(last.confidence * 100)}%
          </span>
        </div>
      )}
      <div className="overlay-top">
        <span className="mono" style={{ fontWeight: 700, background: 'rgba(15,23,42,.7)', padding: '1px 6px', borderRadius: 3 }}>{cam.id}</span>
        {offline ? <span style={{ background: '#DC2626', color: '#fff', fontSize: 10, fontWeight: 700, padding: '1px 6px', borderRadius: 3 }}>OFFLINE</span>
          : <span style={{ color: cam.status === 'degraded' ? '#FBBF24' : '#F87171', fontWeight: 700, animation: 'blink 1.6s infinite', background: 'rgba(15,23,42,.7)', padding: '1px 6px', borderRadius: 3 }}>● {cam.status === 'degraded' ? 'DEGRADED' : 'LIVE'}</span>}
      </div>
      <div className="overlay-bottom">
        <span style={{ lineHeight: 1.35, minWidth: 0 }}><span style={{ fontWeight: 600 }}>{cam.name}</span><br /><span style={{ color: '#94A3B8' }}>{zoneName(cam.zoneId)} · {cam.status === 'offline' ? 'no signal' : `${cam.fps} fps`}</span></span>
        {offline && (USE_MOCK_REALTIME
          ? <span style={{ color: '#93C5FD', fontSize: 10.5, textAlign: 'right' }}><CloudSyncOutlined /> edge cache<br />{cam.edgeCache} events</span>
          : cam.health === 'offline_caching' && <span style={{ color: '#93C5FD', fontSize: 10.5, textAlign: 'right' }}><CloudSyncOutlined /> caching<br />at the edge</span>)}
      </div>
    </div>
  );
};

const LiveMonitor = () => {
  const { cameras, detections: liveDetections, zones } = useScoped();
  const { connected, reconnectIn, discarded, mode } = useRealtime();
  const [frozen, setFrozen] = useState(null); // pause = freeze what is on screen while recording continues
  const paused = frozen !== null;
  const detections = frozen || liveDetections;
  const now = useNow(1000);
  const rate = useRate(detections);
  const [camFilter, setCamFilter] = useState('all');
  const [zoneFilter, setZoneFilter] = useState('all');
  const [q, setQ] = useState('');
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const [open, setOpen] = useState(null);

  const visibleCams = cameras.filter((c) => zoneFilter === 'all' || c.zoneId === zoneFilter);
  const feed = useMemo(() => detections.filter((d) =>
    (zoneFilter === 'all' || d.zoneId === zoneFilter)
    && (camFilter === 'all' || d.cameraId === camFilter)
    && (!flaggedOnly || d.watchlistHit || d.clone)
    && (!q || (d.plate || d.reidMatch || '').includes(q.toUpperCase().trim()) || d.type.toLowerCase().includes(q.toLowerCase().trim()) || d.color.toLowerCase().includes(q.toLowerCase().trim()))
  ).slice(0, 40), [detections, zoneFilter, camFilter, flaggedOnly, q]);
  const lastBy = (id) => detections.find((d) => d.cameraId === id);
  const onlineCount = visibleCams.filter((c) => c.status !== 'offline').length;

  return (
    <div>
      <PageTop
        title="Live Detection Feed"
        sub="Real-time plates, vehicle attributes and watchlist matches from every connected camera in your scope."
        right={(
          <>
            <Tooltip title={paused ? 'Resume the live stream' : 'Pause incoming events on screen'}>
              <Button icon={paused ? <PlayCircleOutlined /> : <PauseCircleOutlined />} onClick={() => setFrozen(paused ? null : liveDetections)}>{paused ? 'Resume' : 'Pause'}</Button>
            </Tooltip>
            {USE_MOCK_REALTIME && (
              <Tooltip title="Demo: simulates a lost WebSocket connection. The monitor reconnects automatically every 5 seconds.">
                <Button icon={<DisconnectOutlined />} onClick={simulateDrop} disabled={!connected}>Simulate drop</Button>
              </Tooltip>
            )}
          </>
        )}
      />

      {!connected && <Alert type="error" showIcon style={{ marginBottom: 16 }} title="Connection to the live feed was lost" description={`Trying to reconnect automatically${reconnectIn ? ` (next attempt in ${reconnectIn}s)` : '...'}. Events during the outage are not shown here but remain stored on the edge devices.`} />}
      {paused && <Alert type="warning" showIcon style={{ marginBottom: 16 }} title="Live updates are paused" description="Detections are still being recorded. Resume to see new events appear." />}
      {connected && onlineCount === 0 && <Alert type="warning" showIcon style={{ marginBottom: 16 }} title="No active camera feeds" description="Every camera in this view is offline. Contact the super administrator." />}

      <Row gutter={[12, 12]} style={{ marginBottom: 16 }}>
        {[['Connection', connected ? 'Connected' : 'Reconnecting', connected ? 'var(--success)' : 'var(--danger)'], ['Source', mode, 'var(--text)'], ['Detections / min', rate, 'var(--text)'], ['Cameras online', `${onlineCount} / ${visibleCams.length}`, 'var(--text)'], ['Low-confidence discarded', discarded, 'var(--warning)']].map(([k, v, c]) => (
          <Col key={k} xs={12} md={8} xl={{ flex: '1 1 0' }}>
            <div className="panel" style={{ padding: '12px 16px' }}>
              <div className="card-sub" style={{ fontSize: 12, fontWeight: 500 }}>{k}</div>
              <div className="num" style={{ fontSize: 18, fontWeight: 600, color: c, marginTop: 2, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{v}</div>
            </div>
          </Col>
        ))}
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={13}>
          <Card>
            <CardHead icon={<VideoCameraOutlined />} title="Camera Wall" sub="Boxes appear on a camera the moment it reads a plate. Click a feed to open the last detection." />
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(170px, 1fr))', gap: 10, marginTop: 8 }}>
              {visibleCams.map((c) => <CameraTile key={`${c.id}-${c.previewPort || ""}`} cam={c} last={lastBy(c.id)} now={now} onClick={setOpen} />)}
              {visibleCams.length === 0 && <Empty description="No cameras registered in this zone" />}
            </div>
          </Card>
        </Col>
        <Col xs={24} xl={11}>
          <Card>
            <CardHead icon={<ThunderboltOutlined />} title="Detection Stream" right={<Pill tone="neutral">{feed.length} shown</Pill>} />
            <div className="toolbar" style={{ marginBottom: 14 }}>
              <Input allowClear prefix={<SearchOutlined />} placeholder="Plate, colour or type" value={q} onChange={(e) => setQ(e.target.value)} style={{ width: 190 }} />
              {zones.length > 1 && <Select aria-label="Filter by zone" value={zoneFilter} onChange={(v) => { setZoneFilter(v); setCamFilter('all'); }} style={{ width: 130 }} options={[{ value: 'all', label: 'All zones' }, ...zones.map((z) => ({ value: z.id, label: z.name }))]} />}
              <Select aria-label="Filter by camera" value={camFilter} onChange={setCamFilter} style={{ width: 130 }} options={[{ value: 'all', label: 'All cameras' }, ...visibleCams.map((c) => ({ value: c.id, label: c.id }))]} />
              <span style={{ display: 'inline-flex', alignItems: 'center', gap: 8, fontSize: 13, color: 'var(--text-2)' }}><Switch size="small" aria-label="Flagged only" checked={flaggedOnly} onChange={setFlaggedOnly} /> Flagged only</span>
            </div>
            <div style={{ maxHeight: 640, overflowY: 'auto', paddingRight: 4 }}>
              {feed.length === 0 && <Empty description="No detections match" />}
              {feed.map((d, i) => <DetectionRow key={d.id} det={d} fresh={i === 0 && now - d.ts < 4000} onClick={() => setOpen(d)} />)}
            </div>
          </Card>
        </Col>
      </Row>
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </div>
  );
};

export default LiveMonitor;
