import { useState } from 'react';
import { Button, Spin } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { Pill } from '../../components/ui/Card';
import { VehicleChip } from '../../components/ui/Tags';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import useRemote from '../../hooks/useRemote';
import { useAction, useRoleNav } from '../../hooks/useData';
import { reportService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { at } from '../gates/parts';

const Row = ({ detection: d, tag, text, onOpen }) => (
  <button type="button" className="camera-row" onClick={onOpen}>
    {d.snapshot ? <img src={mediaUrl(d.snapshot)} alt="" /> : <span className="camera-row-empty">No picture</span>}
    <span style={{ minWidth: 0 }}>
      <span style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}><b className="plate-text">{d.plate || 'Plate not read'}</b><VehicleChip color={d.color} type={d.type} name={d.name} />{tag}</span>
      <span className="card-sub" style={{ display: 'block' }}>{text}</span>
    </span>
  </button>
);

// What the cameras near a citizen's report saw at the time the citizen gave.
const CameraEvidence = ({ report }) => {
  const { data, error, loading } = useRemote(() => reportService.cameras(report), [report.uuid]);
  const [open, setOpen] = useState(null);
  const [run, busy] = useAction();
  const go = useRoleNav();
  if (loading) return <div style={{ textAlign: 'center', padding: 20 }}><Spin /></div>;
  if (error) return <p className="card-sub" style={{ marginTop: 16 }}>Could not load the cameras: {error.message}</p>;
  const search = async () => {
    const r = await run(() => reportService.openSearch(report));
    if (r.ok) go(`incidents/${r.data.id}`);
  };
  const named = data.plate_seen;
  const others = data.vehicles.filter((v) => !named.some((d) => d.id === v.detection.id)).slice(0, 5);
  return (
    <div style={{ marginTop: 20 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
        <div className="card-title" style={{ fontSize: 14 }}>What the cameras saw</div>
        {data.located && <Button size="small" icon={<SearchOutlined />} loading={!!busy} onClick={search}>Full search</Button>}
      </div>
      <div className="card-sub" style={{ margin: '4px 0 8px' }}>
        {at(data.occurred_at)}, {data.margin_min} minutes before and after. {data.time_given ? '' : 'The citizen gave no time, so this is when they sent it. '}
        {!data.located ? 'No place on the map, so only the plate was looked up.'
          : data.cameras.length ? `${data.cameras.map((c) => c.name).join(', ')} within 300 m saw ${data.vehicles_found} vehicle${data.vehicles_found === 1 ? '' : 's'}.` : 'No camera within 300 m.'}
      </div>
      {data.events.map((e) => <div key={e.id} style={{ marginBottom: 8 }}><Pill tone="danger">{e.title}</Pill> <span className="card-sub">{at(e.created_at)}, {e.camera_name}</span></div>)}
      {named.map((d) => <Row key={d.id} detection={d} tag={<Pill tone="success">The plate in the report</Pill>} text={`${at(d.ts)} at ${d.cameraName}`} onOpen={() => setOpen(d)} />)}
      {others.map((v) => <Row key={v.detection.id} detection={v.detection} text={[`${at(v.first_at)} at ${v.detection.cameraName}`, ...v.reasons.map((r) => r.text)].join('. ')} onOpen={() => setOpen(v.detection)} />)}
      <DetectionDrawer det={open} onClose={() => setOpen(null)} />
    </div>
  );
};
export default CameraEvidence;
