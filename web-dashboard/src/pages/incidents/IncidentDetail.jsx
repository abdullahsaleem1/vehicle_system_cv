import { useState } from 'react';
import { Alert, Button, Checkbox, Col, Empty, Input, Row, Select, Spin } from 'antd';
import { AimOutlined, ArrowLeftOutlined, EditOutlined, FileAddOutlined } from '@ant-design/icons';
import { useParams } from 'react-router-dom';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import { VehicleChip } from '../../components/ui/Tags';
import PlateBadge from '../../components/charts/PlateBadge';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import { IncidentMap } from '../../components/maps/Maps';
import useRemote from '../../hooks/useRemote';
import { useAction, useLookups, useRoleNav } from '../../hooks/useData';
import { incidentService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import useAuthStore from '../../store/authStore';
import { can } from '../../utils/access';
import { at, LoadError } from '../gates/parts';
import { IncidentForm, KINDS, LEVELS } from './parts';

const RADII = [[200, '200 m'], [500, '500 m'], [1000, '1 km'], [2000, '2 km'], [5000, '5 km']].map(([value, label]) => ({ value, label }));
const SPANS = [[15, '15 min'], [30, '30 min'], [60, '1 hour'], [180, '3 hours'], [720, '12 hours']].map(([value, label]) => ({ value, label }));

const Vehicle = ({ v, picked, onPick, onOpen, onTrack }) => {
  const d = v.detection;
  const [label, tone] = LEVELS[v.level];
  return (
    <div className="incident-vehicle">
      {onPick && <Checkbox checked={picked} onChange={onPick} aria-label={`Choose ${v.plate_display || 'this vehicle'}`} />}
      <button type="button" className="incident-picture" onClick={onOpen} aria-label="One sighting">
        {d.snapshot ? <img src={mediaUrl(d.snapshot)} alt="" /> : <span className="card-sub">No picture</span>}
      </button>
      <div style={{ flex: 1, minWidth: 220 }}>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
          <Pill tone={tone} dot>{label}</Pill>
          {v.plate ? <PlateBadge plate={v.plate_display} size={0.5} /> : <b>Plate not read</b>}
          <VehicleChip color={d.color} type={d.type} name={d.name} />
          {v.resident && <Pill tone="success">Resident</Pill>}
          {v.often_here && <Pill tone="neutral">Often here</Pill>}
        </div>
        {v.reasons.length > 0 && <ul className="incident-reasons">{v.reasons.map((r) => <li key={r.code + r.text}>{r.text}</li>)}</ul>}
        <div className="card-sub" style={{ marginTop: 6 }}>
          {v.times_seen === 1 ? `Seen at ${at(v.first_at)}` : `Seen ${v.times_seen} times, ${at(v.first_at)} to ${at(v.last_at)}`}, {v.closest_m} m away.
          {v.last_seen && ` Last seen ${at(v.last_seen.at)} at ${v.last_seen.camera_name}.`}
          {v.whereabouts === 'inside' && ' Not seen leaving the town.'}
        </div>
      </div>
      {v.plate && <Button size="small" icon={<AimOutlined />} onClick={onTrack}>Follow</Button>}
    </div>
  );
};

const Found = ({ incident, filters, onCase }) => {
  const { data, error, loading, reload } = useRemote(() => incidentService.vehicles(incident.id, filters), [incident.id, incident.occurred_at, incident.lat, incident.lng, filters]);
  const [picked, setPicked] = useState([]);
  const [open, setOpen] = useState(null);
  const [run, busy] = useAction();
  const user = useAuthStore((s) => s.user);
  const go = useRoleNav();
  if (loading) return <Card><div style={{ textAlign: 'center', padding: 40 }}><Spin /></div></Card>;
  if (error) return <LoadError error={error} reload={reload} />;
  const { cameras, vehicles, nearest_camera: nearest } = data;
  const down = cameras.filter((c) => c.health !== 'online');
  const manage = can(user, 'cases.manage');
  const openCase = async () => {
    const r = await run(() => incidentService.openCase(incident.id, picked), { success: (c) => `${picked.length} added to ${c.case_number}` });
    if (r.ok) { setPicked([]); onCase(); }
  };
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={16}>
        <Card style={{ height: 'auto' }}>
          <CardHead title={`Vehicles nearby (${data.vehicles_found})`} sub={`${at(data.since)} to ${at(data.until)}. The order is a suggestion of where to look first. It is not proof that a vehicle was involved.`}
            right={manage && <Button type="primary" icon={<FileAddOutlined />} disabled={!picked.length} loading={!!busy} onClick={openCase}>{incident.case_number ? 'Add to the case' : 'Open a case'}{picked.length > 0 && ` (${picked.length})`}</Button>} />
          {data.capped && <Alert type="warning" showIcon style={{ marginBottom: 12 }} title="Too many vehicles for one search. Choose a smaller area or a shorter time." />}
          {data.not_understood.length > 0 && <Alert type="info" showIcon style={{ marginBottom: 12 }} title={`Not understood in the description: ${data.not_understood.join(', ')}`} />}
          {vehicles.map((v) => {
            const id = v.detection.id;
            return <Vehicle key={id} v={v} picked={picked.includes(id)} onOpen={() => setOpen(v.detection)} onTrack={() => go(`vehicle-tracking?q=${v.plate}`)}
              onPick={manage ? () => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-20))) : null} />;
          })}
          {vehicles.length < data.vehicles_found && <div className="card-sub" style={{ paddingTop: 12 }}>The first {vehicles.length} are shown.</div>}
          {!vehicles.length && <Empty description={cameras.length ? 'No vehicle was seen here in this time'
            : `No camera within ${data.radius_m} m.${nearest ? ` The nearest is ${nearest.name}, ${nearest.distance_m < 1000 ? `${Math.round(nearest.distance_m)} m` : `${(nearest.distance_m / 1000).toFixed(1)} km`} away.` : ''}`} />}
        </Card>
      </Col>
      <Col xs={24} xl={8}>
        <Card style={{ height: 'auto' }}>
          <CardHead title={`Cameras searched (${cameras.length})`} />
          <IncidentMap point={[incident.lat, incident.lng]} radius={data.radius_m} cameras={cameras.map((c) => ({ ...c, status: c.health === 'online' ? 'online' : 'offline' }))} height={280} />
          <div style={{ display: 'grid', gap: 6, marginTop: 12, fontSize: 13 }}>
            {cameras.map((c) => <div key={c.id} style={{ display: 'flex', justifyContent: 'space-between', gap: 8 }}><span>{c.name}</span><span className="card-sub">{c.distance_m} m</span></div>)}
          </div>
          {down.length > 0 && <div className="card-sub" style={{ marginTop: 10 }}>{down.length === 1 ? '1 of these cameras is' : `${down.length} of these cameras are`} not online now.</div>}
        </Card>
      </Col>
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </Row>
  );
};

const IncidentDetail = () => {
  const { incidentId } = useParams();
  const { data: incident, error, reload } = useRemote(() => incidentService.get(incidentId), [incidentId]);
  const { zoneName } = useLookups();
  const go = useRoleNav();
  const [edit, setEdit] = useState(false);
  const [filters, setFilters] = useState({ radius_m: 500, minutes_before: 30, minutes_after: 30, looks: '' });
  const set = (k) => (v) => setFilters((f) => ({ ...f, [k]: v }));
  if (error) return <LoadError error={error} reload={reload} />;
  if (!incident) return <div style={{ textAlign: 'center', padding: 60 }}><Spin /></div>;
  return (
    <div>
      <PageTop title={`${KINDS[incident.kind]}, ${at(incident.occurred_at)}`} sub={`${incident.reference} · ${incident.address ? `${incident.address}, ` : ''}${zoneName(incident.zone_id)}`}
        right={<><Button icon={<ArrowLeftOutlined />} onClick={() => go('incidents')}>All incidents</Button><Button icon={<EditOutlined />} onClick={() => setEdit(true)}>Correct</Button></>} />
      <Card style={{ marginBottom: 16, height: 'auto' }}>
        <p style={{ margin: '0 0 14px' }}>{incident.description}</p>
        <div className="incident-filters">
          <label>Area<Select value={filters.radius_m} onChange={set('radius_m')} options={RADII} /></label>
          <label>Before<Select value={filters.minutes_before} onChange={set('minutes_before')} options={SPANS} /></label>
          <label>After<Select value={filters.minutes_after} onChange={set('minutes_after')} options={SPANS} /></label>
          <label className="wide">What the vehicle looked like (optional)<Input.Search allowClear maxLength={200} enterButton="Search" placeholder="white Civic" onSearch={set('looks')} /></label>
        </div>
        {incident.case_number && <div style={{ marginTop: 12 }}><Pill tone="primary">{incident.case_number}</Pill></div>}
      </Card>
      <Found incident={incident} filters={filters} onCase={reload} />
      {edit && <IncidentForm open incident={incident} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} />}
    </div>
  );
};
export default IncidentDetail;
