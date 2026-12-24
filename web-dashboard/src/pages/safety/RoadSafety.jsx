import { useState } from 'react';
import { Button, Empty, Popconfirm, Segmented, Select, Spin, Table } from 'antd';
import { useSearchParams } from 'react-router-dom';
import { Card, PageTop, Pill } from '../../components/ui/Card';
import { AlertStatusTag } from '../../components/ui/Tags';
import { RoadsMap } from '../../components/maps/Maps';
import { useAction, useLookups, useRoleNav, useScoped } from '../../hooks/useData';
import useRemote from '../../hooks/useRemote';
import { safetyService } from '../../services/dataService';
import { fmtPlate, mediaUrl } from '../../services/backend';
import { can } from '../../utils/access';
import { fmtDateTime, timeAgo } from '../../utils/format';
import { LoadError } from '../gates/parts';
import AccidentDrawer from './AccidentDrawer';

const PERIODS = [7, 30, 90, 365].map((value) => ({ value, label: `Last ${value} days` }));
const KIND = { wrong_way: 'Wrong way', speed: 'Speeding', sudden_decel: 'Hard braking', accident: 'In an accident' };
const Loading = () => <Card><div style={{ textAlign: 'center', padding: 40 }}><Spin /></div></Card>;
const Period = ({ days, setDays }) => <Select aria-label="Period" value={days} onChange={setDays} options={PERIODS} style={{ width: 150 }} />;

const Accidents = ({ onOpen }) => {
  const { alerts } = useScoped();
  const { zoneName } = useLookups();
  const rows = alerts.filter((a) => a.type === 'accident').sort((a, b) => b.ts - a.ts);
  if (!rows.length) return <Card><Empty description="No accident has been reported" /></Card>;
  return (
    <div className="seen-grid">
      {rows.map((a) => {
        const outcome = a.details.response?.outcome;
        const left = (a.details.vehicles || []).filter((v) => v.left_scene).length;
        return (
          <button type="button" key={a.id} className="panel seen-card" onClick={() => onOpen(a.id)}>
            {a.snapshot ? <img src={mediaUrl(a.snapshot)} alt="" /> : <span className="seen-none card-sub">No picture</span>}
            <span className="seen-text">
              <b>{a.details.camera}</b>
              <span className="card-sub">{zoneName(a.zoneId)} · {timeAgo(a.ts)}</span>
              <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                {outcome === 'confirmed' ? <Pill tone="danger">Confirmed</Pill> : outcome === 'false_alarm' ? <Pill tone="neutral">False alarm</Pill> : <AlertStatusTag status={a.status} />}
                {left > 0 && outcome !== 'false_alarm' && <Pill tone="warning">{left} left the scene</Pill>}
              </span>
            </span>
          </button>
        );
      })}
    </div>
  );
};

const Drivers = () => {
  const { user } = useScoped();
  const go = useRoleNav();
  const [days, setDays] = useState(90);
  const [run, busy] = useAction();
  const { data, error, loading, reload } = useRemote(() => safetyService.drivers(days), [days]);
  const warn = async (r) => { const x = await run(() => safetyService.warn(r.plate), { success: 'Warning sent to the owner', key: r.plate }); if (x.ok) reload(); };
  const columns = [
    { title: 'Plate', dataIndex: 'plate', render: (v, r) => <div><a className="plate-text" onClick={() => go(`vehicle-tracking?q=${v}`)}>{fmtPlate(v)}</a>{r.vehicle && <div className="card-sub">{r.vehicle}</div>}</div> },
    { title: 'Dangerous driving', dataIndex: 'kinds', render: (k) => <span style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>{Object.entries(k).map(([name, n]) => <Pill key={name} tone="warning">{KIND[name]} × {n}</Pill>)}</span> },
    { title: 'In accidents', dataIndex: 'accidents', width: 110 },
    { title: 'Last time', dataIndex: 'last_at', width: 140, render: (v) => fmtDateTime(Date.parse(v)) },
    { title: 'Warning', width: 190, render: (_, r) => (
      <div>
        {r.is_resident && can(user, 'reports.review')
          ? <Popconfirm title="Send a safety warning?" description="The owner sees it in the app. It lists what was recorded. It is not a fine." onConfirm={() => warn(r)}><Button size="small" loading={busy === r.plate}>Send a warning</Button></Popconfirm>
          : !r.is_resident && <span className="card-sub">Not a registered resident</span>}
        {r.last_warned_at && <div className="card-sub" style={{ marginTop: 4 }}>Warned {timeAgo(Date.parse(r.last_warned_at))}</div>}
      </div>) },
  ];
  const events = (r) => r.events.map((e) => (
    <div className="accident-row" key={e.alert_id}><span>{KIND[e.kind] || e.kind}{e.times > 1 ? ` × ${e.times}` : ''} at {e.place}</span><span className="card-sub">{fmtDateTime(Date.parse(e.at))}</span></div>));
  return (
    <Card>
      <div className="toolbar"><Period days={days} setDays={setDays} /><span className="card-sub">Two or more wrong-way or speeding alerts. Dismissed alerts are left out.</span></div>
      <LoadError error={error} reload={reload} />
      <Table rowKey="plate" size="middle" loading={loading} columns={columns} dataSource={data || []} scroll={{ x: 760 }} pagination={{ pageSize: 10, showSizeChanger: false }}
        expandable={{ expandedRowRender: events }} locale={{ emptyText: 'No vehicle drove dangerously more than once' }} />
    </Card>
  );
};

const Roads = () => {
  const [days, setDays] = useState(30);
  const { data, error, loading, reload } = useRemote(() => safetyService.roads(days), [days]);
  const columns = [
    { title: 'Place', dataIndex: 'camera_name', render: (v, r) => <div><b>{v}</b><div className="card-sub">{r.zone_name}</div></div> },
    ...[['Accidents', 'accidents'], ['Wrong way', 'wrong_way'], ['Speeding', 'speeding'], ['Stopped in the way', 'stopped']].map(([title, k]) => ({ title, dataIndex: k, width: 120, sorter: (a, b) => a[k] - b[k] })),
    { title: 'Worst hour', dataIndex: 'worst_hour', width: 130, render: (h) => (h == null ? '–' : `${String(h).padStart(2, '0')}:00 to ${String((h + 1) % 24).padStart(2, '0')}:00`) },
  ];
  if (loading && !data) return <Loading />;
  return (
    <Card>
      <div className="toolbar"><Period days={days} setDays={setDays} /><span className="card-sub">Counted at each camera. A place without a camera cannot appear here.</span></div>
      <LoadError error={error} reload={reload} />
      {data?.length > 0 && <div style={{ borderRadius: 8, overflow: 'hidden', marginBottom: 16 }}><RoadsMap roads={data} /></div>}
      <Table rowKey="camera_id" size="middle" columns={columns} dataSource={data || []} scroll={{ x: 760 }} pagination={{ pageSize: 10, showSizeChanger: false }} locale={{ emptyText: 'No incidents in this period' }} />
    </Card>
  );
};

const TABS = [['accidents', 'Accidents', Accidents], ['drivers', 'Repeat drivers', Drivers], ['roads', 'Dangerous roads', Roads]];

const RoadSafety = () => {
  const { user } = useScoped();
  const [params, setParams] = useSearchParams();
  const tabs = TABS.filter(([k]) => k !== 'drivers' || can(user, 'vehicles.search'));
  const [tab, , Page] = tabs.find(([k]) => k === params.get('tab')) || tabs[0];
  return (
    <div>
      <PageTop title="Road Safety" sub="Accidents and dangerous driving inside the town, from the cameras on its roads."
        right={<Segmented value={tab} onChange={(v) => setParams({ tab: v })} options={tabs.map(([value, label]) => ({ value, label }))} />} />
      <Page onOpen={(id) => setParams({ accident: id })} />
      <AccidentDrawer id={params.get('accident')} onClose={() => setParams({})} />
    </div>
  );
};
export default RoadSafety;
