import { useState } from 'react';
import { Button, Input, Upload, Modal, Select, Popconfirm, Row, Col, Segmented } from 'antd';
import { AimOutlined, CheckOutlined, CameraOutlined, EnvironmentOutlined, SearchOutlined, CloseOutlined, WarningOutlined } from '@ant-design/icons';
import { Card, CardHead, PageTop, Pill, EmptyState } from '../../components/ui/Card';
import { SeverityTag, AlertStatusTag, VehicleChip } from '../../components/ui/Tags';
import { PatrolMap } from '../../components/maps/Maps';
import { useScoped, useNow, useAction, useLookups, useRoleNav } from '../../hooks/useData';
import { alertService, caseService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { timeAgo } from '../../utils/format';
import { can } from '../../utils/access';

const DAY = 86400000;
const RANK = { high: 0, medium: 1, low: 2 };
const km = (a, b) => {
  const r = Math.PI / 180;
  const h = Math.sin((b.lat - a.lat) * r / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin((b.lng - a.lng) * r / 2) ** 2;
  return 12742 * Math.asin(Math.sqrt(h));
};
const far = (d) => (d < 1 ? `${Math.round(d * 100) * 10} m` : `${d.toFixed(1)} km`);

// Made for a phone: the alerts around the officer, how to get there, and what they did about them.
const Patrol = () => {
  const { alerts, cameras, cases, user } = useScoped();
  const { zoneName } = useLookups();
  const go = useRoleNav();
  const now = useNow(15000);
  const [run, busy] = useAction();
  const [me, setMe] = useState(null);                       // { lat, lng }; stays in this browser
  const [locating, setLocating] = useState(false);
  const [locationError, setLocationError] = useState(null);
  const [order, setOrder] = useState('nearest');
  const [plate, setPlate] = useState('');
  const [photo, setPhoto] = useState(null);                 // { alert, file, caseId }

  const locate = () => {
    if (!navigator.geolocation || !window.isSecureContext) { setLocationError('The browser gives a location only to secure (https) pages.'); return; }
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (p) => { setMe({ lat: p.coords.latitude, lng: p.coords.longitude }); setLocating(false); setLocationError(null); setOrder('nearest'); },
      () => { setLocating(false); setLocationError('Your location was not shared. Alerts are sorted by urgency.'); },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 30000 });
  };
  const camera = Object.fromEntries(cameras.map((c) => [c.id, c]));
  const byUrgency = (a, b) => RANK[a.severity] - RANK[b.severity] || b.ts - a.ts;
  const nearest = me && order === 'nearest';
  const list = alerts.filter((a) => a.status !== 'Closed' && now - a.ts < DAY)
    .map((a) => { const c = camera[a.cameraId] || (a.details.lat != null ? { lat: a.details.lat, lng: a.details.lng } : null); return { ...a, place: c, distance: me && c ? km(me, c) : null }; })
    .sort((a, b) => (nearest ? (a.distance ?? 1e9) - (b.distance ?? 1e9) || byUrgency(a, b) : byUrgency(a, b)));
  const openCases = cases.filter((c) => c.status !== 'Closed');
  const upload = async () => {
    const r = await run(() => caseService.addEvidence(photo.caseId, { refType: 'file', note: `Taken on patrol. Alert ${photo.alert.id}: ${photo.alert.reason}` }, photo.file), { success: `Added to ${photo.caseId}`, key: 'photo' });
    if (r.ok) setPhoto(null);
  };

  return (
    <div>
      <PageTop title="Patrol" sub="Open alerts from the last 24 hours, for use on a phone."
        right={<Button type={me ? 'default' : 'primary'} icon={<AimOutlined />} loading={locating} onClick={locate}>{me ? 'Update my location' : 'Use my location'}</Button>} />
      {locationError && <p className="card-sub" style={{ marginBottom: 12 }}>{locationError}</p>}
      <Row gutter={[16, 16]}>
        <Col xs={24} lg={10}>
          {can(user, 'vehicles.search') && (
            <Card style={{ height: 'auto', marginBottom: 16 }}>
              <CardHead icon={<SearchOutlined />} title="Check a plate" />
              <Input.Search size="large" enterButton="Check" placeholder="LEA-1234" value={plate} onChange={(e) => setPlate(e.target.value.toUpperCase())}
                onSearch={(v) => v.trim() && go(`vehicle-tracking?q=${encodeURIComponent(v.trim())}`)} aria-label="Plate to check" />
            </Card>
          )}
          <Card style={{ height: 'auto' }} padding={10}><PatrolMap me={me} alerts={list.filter((a) => a.place)} height={280} /></Card>
        </Col>
        <Col xs={24} lg={14}>
          {me && <Segmented block style={{ marginBottom: 12 }} value={order} onChange={setOrder} options={[{ value: 'nearest', label: 'Nearest first' }, { value: 'urgent', label: 'Most urgent first' }]} />}
          {!list.length && <Card><EmptyState title="No open alerts" sub="New alerts appear here by themselves." /></Card>}
          <div style={{ display: 'grid', gap: 12 }}>
            {list.slice(0, 30).map((a) => (
              <Card key={a.id} style={{ height: 'auto' }} padding={14}>
                <div style={{ display: 'flex', gap: 12 }}>
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginBottom: 6 }}><SeverityTag severity={a.severity} /><AlertStatusTag status={a.status} />{a.distance != null && <Pill tone="primary">{far(a.distance)} away</Pill>}</div>
                    <div style={{ color: 'var(--text)', fontWeight: 600, fontSize: 15, overflowWrap: 'anywhere' }}>{a.reason}</div>
                    <div className="card-sub" style={{ marginTop: 4 }}>{a.cameraName || 'No camera'} · {zoneName(a.zoneId)} · {timeAgo(a.ts)}</div>
                    {a.vehicleType && <div style={{ marginTop: 4 }}><VehicleChip color={a.color} type={a.vehicleType} name={a.vehicleName} /></div>}
                  </div>
                  {a.snapshot && <img src={mediaUrl(a.snapshot)} alt="Vehicle" style={{ width: 96, height: 72, objectFit: 'cover', borderRadius: 6 }} />}
                </div>
                <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 12 }}>
                  {a.status !== 'Acknowledged' && <Button type="primary" icon={<CheckOutlined />} loading={busy === `ack-${a.id}`} onClick={() => run(() => alertService.acknowledge(a.id), { success: 'You have this alert', key: `ack-${a.id}` })}>I am on it</Button>}
                  {a.type === 'accident' && <Button danger icon={<WarningOutlined />} onClick={() => go(`road-safety?accident=${a.id}`)}>Pictures and 1122</Button>}
                  {a.place && <Button icon={<EnvironmentOutlined />} target="_blank" rel="noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${a.place.lat},${a.place.lng}`}>Directions</Button>}
                  {openCases.length > 0 && (
                    <Upload accept="image/jpeg,image/png,video/mp4" showUploadList={false}
                      beforeUpload={(file) => { setPhoto({ alert: a, file, caseId: openCases.some((c) => c.id === a.caseId) ? a.caseId : openCases[0].id }); return false; }}>
                      <Button icon={<CameraOutlined />}>Add evidence</Button>
                    </Upload>
                  )}
                  {a.status === 'Acknowledged' && (
                    <Popconfirm title="Close this alert?" description="Close it when you have dealt with it on site." onConfirm={() => run(() => alertService.close(a.id, 'Dealt with on patrol'), { success: 'Alert closed', key: `done-${a.id}` })}>
                      <Button icon={<CloseOutlined />} loading={busy === `done-${a.id}`}>Close</Button>
                    </Popconfirm>
                  )}
                </div>
              </Card>
            ))}
          </div>
        </Col>
      </Row>
      <Modal open={!!photo} title="Add evidence to a case" okText="Upload" confirmLoading={busy === 'photo'} onOk={upload} onCancel={() => setPhoto(null)}>
        <p className="card-sub" style={{ marginBottom: 10 }}>{photo?.file.name}</p>
        <Select style={{ width: '100%' }} aria-label="Case" value={photo?.caseId} onChange={(caseId) => setPhoto((p) => ({ ...p, caseId }))} options={openCases.map((c) => ({ value: c.id, label: `${c.id} · ${c.title}` }))} />
      </Modal>
    </div>
  );
};
export default Patrol;
