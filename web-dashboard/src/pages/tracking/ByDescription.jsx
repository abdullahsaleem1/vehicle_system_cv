import { useState } from 'react';
import { Input, Empty, Spin } from 'antd';
import { useSearchParams } from 'react-router-dom';
import { Card, Pill } from '../../components/ui/Card';
import PlateBadge from '../../components/charts/PlateBadge';
import { VehicleChip } from '../../components/ui/Tags';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import useRemote from '../../hooks/useRemote';
import { describeService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { fmtDateTime } from '../../utils/format';
import { LoadError } from '../gates/parts';

const EXAMPLES = ['red Mehran yesterday', 'white Corolla last 3 days', 'black motorcycle last night', 'grey SUV with plate LEA'];

const Vehicle = ({ d, onOpen }) => (
  <button type="button" className="panel seen-card" onClick={() => onOpen(d)}>
    {d.snapshot ? <img src={mediaUrl(d.snapshot)} alt="" /> : <span className="seen-none card-sub">No picture</span>}
    <span className="seen-text">
      <VehicleChip color={d.color} type={d.type} name={d.name} />
      {d.plate ? <PlateBadge plate={d.plate} size={0.5} /> : <span className="card-sub">Plate not read</span>}
      <span className="card-sub">{d.cameraName} · {fmtDateTime(d.ts)}</span>
    </span>
  </button>
);

const Group = ({ title, sub, items, onOpen }) => items.length > 0 && (
  <Card style={{ height: 'auto', marginBottom: 16 }}>
    <div className="card-title">{title} ({items.length})</div>
    <div className="card-sub" style={{ marginBottom: 12 }}>{sub}</div>
    <div className="seen-grid">{items.map((d) => <Vehicle key={d.id} d={d} onOpen={onOpen} />)}</div>
  </Card>
);

const Found = ({ text }) => {
  const { data, error, loading, reload } = useRemote(() => describeService.search(text), [text]);
  const [open, setOpen] = useState(null);
  if (loading) return <Card><div style={{ textAlign: 'center', padding: 40 }}><Spin /></div></Card>;
  if (error) return <LoadError error={error} reload={reload} />;
  const { understood: u, items } = data;
  const used = [u.colors.join(' or '), [u.make, u.model].filter(Boolean).join(' '), u.body_types.join(' or '), u.plate_part && `plate with ${u.plate_part}`, ...u.places,
    u.since && `${fmtDateTime(u.since)} to ${fmtDateTime(u.until)}`].filter(Boolean);
  const looks = u.colors.length || u.make || u.body_types.length || u.plate_part;
  return (
    <>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 16 }}>
        {used.length > 0 && <span className="card-sub">Searched for</span>}
        {used.map((w) => <Pill key={w} tone="primary">{w}</Pill>)}
        {u.unused.length > 0 && <><span className="card-sub">Not understood</span>{u.unused.map((w) => <Pill key={w} tone="warning">{w}</Pill>)}</>}
      </div>
      <Group title="Matches" sub="Every detail fits. Newest first." items={items.filter((d) => d.fullMatch)} onOpen={setOpen} />
      <Group title="Possible matches" sub="The colour is close, or the camera could not read one of the details." items={items.filter((d) => !d.fullMatch)} onOpen={setOpen} />
      {items.length === 0 && <Card><Empty description={looks ? 'No vehicle fits this description' : 'Say what the vehicle looked like: its colour, make, model or type'} /></Card>}
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </>
  );
};

// FR-17: find a vehicle without its plate, for example after a hit and run.
const ByDescription = () => {
  const [params, setParams] = useSearchParams();
  const text = params.get('text') || '';
  const search = (v) => { if (v.trim().length >= 3) setParams({ by: 'description', text: v.trim() }); };
  return (
    <>
      <Card style={{ marginBottom: 16, height: 'auto' }}>
        <Input.Search key={text} defaultValue={text} size="large" enterButton="Search" maxLength={200} onSearch={search}
          aria-label="Describe the vehicle" placeholder="For example: red Mehran near Gate 2 last night" style={{ maxWidth: 680 }} />
        <div style={{ marginTop: 12, display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
          <span className="card-sub">Try:</span>
          {EXAMPLES.map((e) => <button type="button" key={e} className="tag seen-try" data-help="Example search" onClick={() => search(e)}>{e}</button>)}
        </div>
      </Card>
      {text ? <Found text={text} /> : <Card><Empty description="Write the colour, make, model or type, and where and when it was seen" /></Card>}
    </>
  );
};
export default ByDescription;
