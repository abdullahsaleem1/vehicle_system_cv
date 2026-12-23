import { useState } from 'react';
import { Row, Col, Input, Select, Segmented, Form, Alert, Timeline, Empty, Button, Spin } from 'antd';
import { SearchOutlined, CarOutlined, NodeIndexOutlined, HistoryOutlined, PlusOutlined } from '@ant-design/icons';
import { useSearchParams } from 'react-router-dom';
import { Card, CardHead, PageTop, Pill } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import { VehicleChip } from '../../components/ui/Tags';
import { PathMap } from '../../components/maps/Maps';
import VehicleRecord from '../../components/common/VehicleRecord';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import useRemote from '../../hooks/useRemote';
import { useScoped, useAction } from '../../hooks/useData';
import { vehicleService, watchlistService } from '../../services/dataService';
import { can } from '../../utils/access';
import { fmtDateTime, timeAgo } from '../../utils/format';
import { LoadError, plateRules } from '../gates/parts';
import ByDescription from './ByDescription';

const PERIODS = [{ value: 24, label: 'Last 24 hours' }, { value: 168, label: 'Last 7 days' }, { value: 720, label: 'Last 30 days' }];
const Line = ({ label, children }) => (
  <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, paddingBottom: 8, borderBottom: '1px solid var(--border)' }}><span className="card-sub">{label}</span><span>{children}</span></div>
);

const Result = ({ plate, reason, hours }) => {
  const { data, error, loading, reload } = useRemote(() => vehicleService.summary(plate, { reason, hours }), [plate, reason, hours]);
  const { user, alerts, detections } = useScoped();
  const [run, busy] = useAction();
  const [open, setOpen] = useState(null);
  if (loading) return <Card><div style={{ textAlign: 'center', padding: 40 }}><Spin /></div></Card>;
  if (error) return <LoadError error={error} reload={reload} />;
  const { sightings } = data;
  const latest = sightings[sightings.length - 1];
  // a plate corrected in the drawer moves that sighting to another vehicle
  const corrected = open && detections.find((d) => d.id === open.id && d.plate !== data.plate);
  const plateAlerts = alerts.filter((a) => a.plate === data.plate && a.status !== 'Closed');
  const suspect = plateAlerts.filter((a) => ['clone', 'plate_mismatch'].includes(a.type));
  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={9}>
        <Card>
          <CardHead icon={<CarOutlined />} title="Vehicle Profile" />
          <div style={{ textAlign: 'center', margin: '8px 0 16px' }}><PlateBadge plate={data.plate} size={0.85} /></div>
          <div style={{ display: 'grid', gap: 10, fontSize: 13 }}>
            {latest && <Line label="Last seen as"><VehicleChip color={latest.color} type={latest.type} name={latest.name} /></Line>}
            <Line label="Sightings"><b style={{ color: 'var(--text)' }}>{sightings.length === 1000 ? '1,000 (newest)' : sightings.length}</b></Line>
            {latest && <Line label="First / last seen">{timeAgo(sightings[0].ts)} / {timeAgo(latest.ts)}</Line>}
            <Line label="Cameras">{new Set(sightings.map((s) => s.cameraId)).size}</Line>
            <Line label="Open alerts">{plateAlerts.length}</Line>
          </div>
          <div style={{ margin: '16px 0', display: 'flex', gap: 8, flexWrap: 'wrap' }}>
            {data.watchReason ? <Pill tone="danger" dot>On watchlist · {data.watchReason}</Pill> : <Pill tone="success" dot>Not on watchlist</Pill>}
          </div>
          <VehicleRecord registry={data.registry} />
          {suspect.length > 0 && <Alert style={{ marginTop: 16 }} type="warning" showIcon title="Possible false plate" description={suspect.map((a) => <div key={a.id}>{a.reason}.</div>)} />}
          {!data.watchReason && can(user, 'watchlist.manage') && (
            <Button style={{ marginTop: 14 }} icon={<PlusOutlined />} loading={!!busy}
              onClick={async () => { const r = await run(() => watchlistService.add({ plate: data.plate, reason: 'Suspect', notes: 'Added from Vehicle Tracking' }), { success: 'Added to watchlist' }); if (r.ok) reload(); }}>Add to watchlist</Button>
          )}
        </Card>
      </Col>
      <Col xs={24} xl={15}>
        <Card style={{ marginBottom: 16, height: 'auto' }}>
          <CardHead icon={<NodeIndexOutlined />} title="Travel Path" sub="Oldest to newest. Larger marker = latest position." />
          {sightings.length ? <PathMap height={300} points={sightings.slice(-100).map((s) => ({ id: s.id, lat: s.lat, lng: s.lng, label: `${s.cameraName} · ${fmtDateTime(s.ts)}` }))} /> : <Empty description="No sightings in this period" />}
        </Card>
        {latest && (
          <Card style={{ height: 'auto' }}>
            <CardHead icon={<HistoryOutlined />} title="Sighting History" sub="Newest first. Click a sighting to see its picture." />
            <Timeline style={{ marginTop: 6, maxHeight: 340, overflowY: 'auto', paddingTop: 6 }} items={[...sightings].reverse().slice(0, 50).map((s) => ({
              color: 'blue',
              content: (
                <button type="button" data-help="One sighting" onClick={() => setOpen(s)} style={{ all: 'unset', cursor: 'pointer', fontSize: 13 }}>
                  <b style={{ color: 'var(--text)' }}>{s.cameraName}</b> <span className="card-sub">· {s.zoneName}</span>
                  <div className="card-sub" style={{ fontSize: 11.5 }}>{fmtDateTime(s.ts)} · <VehicleChip color={s.color} type={s.type} name={s.name} /> · {s.correctedAt ? 'plate typed by staff' : `${Math.round(s.confidence * 100)}%`}</div>
                </button>),
            }))} />
          </Card>
        )}
      </Col>
      <DetectionDrawer det={open} onClose={() => { setOpen(null); if (corrected) reload(); }} />
    </Row>
  );
};

// FR-17 / FR-18, API mode. By plate: the server searches every stored sighting and records who searched and why.
const ByPlate = () => {
  const [params, setParams] = useSearchParams();
  const { user } = useScoped();
  const mustSay = user.role === 'operator';
  const q = params.get('q') || '';
  const [asked, setAsked] = useState(null);                 // the last search made with the form
  const [form] = Form.useForm();
  // a link from another page searches at once, unless this person has to give a reason first
  const search = asked?.plate === q ? asked : q && !mustSay ? { plate: q, hours: 168 } : null;
  const submit = (v) => { setAsked({ ...v, plate: v.plate.trim() }); setParams({ q: v.plate.trim() }); };
  return (
    <>
      <Card style={{ marginBottom: 16, height: 'auto' }}>
        <Form key={q} form={form} onFinish={submit} layout="vertical" initialValues={{ plate: q, hours: search?.hours || 168, reason: asked?.reason }}>
          <Row gutter={12}>
            <Col xs={24} md={6}><Form.Item name="plate" label="Plate" rules={plateRules}><Input prefix={<SearchOutlined style={{ color: 'var(--subtle)' }} />} placeholder="LEA-1234" /></Form.Item></Col>
            <Col xs={24} md={9}>
              <Form.Item name="reason" label={mustSay ? 'Reason for the search' : 'Reason (optional)'} rules={mustSay ? [{ required: true, min: 5, whitespace: true, message: 'Say why you are searching for this plate' }] : []}>
                <Input maxLength={300} placeholder="For example: complaint CMP-0012" />
              </Form.Item>
            </Col>
            <Col xs={14} md={5}><Form.Item name="hours" label="Period"><Select options={PERIODS} /></Form.Item></Col>
            <Col xs={10} md={4}><Form.Item label=" "><Button block type="primary" htmlType="submit">Search</Button></Form.Item></Col>
          </Row>
        </Form>
        {user.role !== 'super_admin' && <div className="card-sub">You see sightings in your own zones only.</div>}
      </Card>
      {search ? <Result {...search} /> : <Card><Empty description={q ? 'Give a reason, then press Search' : 'Enter a plate above to start'} /></Card>}
    </>
  );
};

const TrackVehicle = () => {
  const [params, setParams] = useSearchParams();
  const how = params.get('by') === 'description' ? 'description' : 'plate';
  return (
    <div>
      <PageTop title="Vehicle Tracking" sub="Find a vehicle by its plate or by what it looks like. Each search is saved in the audit log."
        right={<Segmented value={how} onChange={(v) => setParams(v === 'plate' ? {} : { by: v })} options={[{ value: 'plate', label: 'By plate' }, { value: 'description', label: 'By description' }]} />} />
      {how === 'plate' ? <ByPlate /> : <ByDescription />}
    </div>
  );
};
export default TrackVehicle;
