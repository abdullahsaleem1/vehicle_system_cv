import { useState } from 'react';
import { Modal, Button, Input, Checkbox, Space, Spin, Empty, Popconfirm } from 'antd';
import { PlusOutlined, DeleteOutlined, UndoOutlined } from '@ant-design/icons';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { cameraService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';

const COLORS = ['#F59E0B', '#0EA5E9', '#A855F7', '#22C55E', '#EF4444', '#14B8A6'];
const px = ([x, y]) => `${x * 1000},${y * 1000}`;
const ready = (l) => l.name.trim() && l.polygon.length >= 3 && (l.direction?.length === 2 || (l.no_stopping && !l.direction));

const Shape = ({ lane, color, active }) => (
  <g>
    <polygon points={lane.polygon.map(px).join(' ')} fill={color} fillOpacity={active ? 0.3 : 0.15} stroke={color} strokeWidth="2" vectorEffect="non-scaling-stroke" />
    {active && lane.polygon.map((p) => <circle key={px(p)} cx={p[0] * 1000} cy={p[1] * 1000} r="9" fill={color} stroke="#fff" />)}
    {lane.direction?.length === 1 && <circle cx={lane.direction[0][0] * 1000} cy={lane.direction[0][1] * 1000} r="12" fill="#fff" stroke={color} strokeWidth="4" />}
    {lane.direction?.length === 2 && (
      <line x1={lane.direction[0][0] * 1000} y1={lane.direction[0][1] * 1000} x2={lane.direction[1][0] * 1000} y2={lane.direction[1][1] * 1000}
        stroke="#fff" strokeWidth="4" vectorEffect="non-scaling-stroke" markerEnd="url(#lane-arrow)" />)}
  </g>
);

// Lanes for the behaviour alerts (wrong way, stopping). Drawn on the camera's newest picture, saved as shares of its size.
const LanesModal = ({ camera, onClose }) => {
  const picture = useRemote(() => cameraService.lastPicture(camera.id), [camera.id]);
  const [lanes, setLanes] = useState(camera.lanes);
  const [at, setAt] = useState(camera.lanes.length ? 0 : -1);
  const [step, setStep] = useState('area');                 // what a click on the picture adds: area or direction
  const [run, busy] = useAction();
  const lane = lanes[at];
  const change = (patch) => setLanes(lanes.map((l, i) => (i === at ? { ...l, ...patch } : l)));
  const add = () => { setLanes([...lanes, { name: `Lane ${lanes.length + 1}`, polygon: [], direction: null, no_stopping: false }]); setAt(lanes.length); setStep('area'); };
  const click = (e) => {
    if (!lane) return;
    const box = e.currentTarget.getBoundingClientRect();
    const p = [(e.clientX - box.left) / box.width, (e.clientY - box.top) / box.height].map((v) => +Math.min(1, Math.max(0, v)).toFixed(4));
    if (step === 'area') { if (lane.polygon.length < 12) change({ polygon: [...lane.polygon, p] }); return; }
    change({ direction: lane.direction?.length === 1 ? [lane.direction[0], p] : [p] });
  };
  const undo = () => (step === 'area' ? change({ polygon: lane.polygon.slice(0, -1) }) : change({ direction: lane.direction?.length === 2 ? [lane.direction[0]] : null }));
  const save = async () => {
    const r = await run(() => cameraService.update(camera.id, { lanes: lanes.map((l) => ({ ...l, name: l.name.trim() })) }), { success: 'Lanes saved. The camera uses them within a minute.' });
    if (r.ok) onClose();
  };
  const hint = !lane ? 'Add a lane to start.'
    : step === 'area' ? `Click the corners of the lane (${lane.polygon.length} placed, at least 3).`
      : lane.direction?.length === 1 ? 'Now click where vehicles go to.' : 'Click where vehicles come from, then where they go to.';
  return (
    <Modal open onCancel={onClose} title={`Lanes of ${camera.name}`} width={860} okText="Save lanes" onOk={save} confirmLoading={!!busy}
      okButtonProps={{ disabled: !lanes.every(ready) }}>
      <p className="card-sub" style={{ margin: '0 0 12px' }}>The camera raises an alert when a vehicle drives against a lane's direction, or stops for 20 seconds where stopping is not allowed.</p>
      {picture.loading ? <div style={{ textAlign: 'center', padding: 60 }}><Spin /></div> : !picture.data ? (
        <Empty description="This camera has not sent a picture yet. Start it, let one vehicle pass, then draw the lanes." />
      ) : (
        <>
          <Space wrap style={{ marginBottom: 10 }}>
            {lanes.map((l, i) => <Button key={i} data-help="One lane" type={i === at ? 'primary' : 'default'} onClick={() => { setAt(i); setStep('area'); }}>{l.name || 'No name'}</Button>)}
            <Button icon={<PlusOutlined />} onClick={add} disabled={lanes.length >= 12}>Add lane</Button>
          </Space>
          <div style={{ position: 'relative', lineHeight: 0, borderRadius: 8, overflow: 'hidden', cursor: lane ? 'crosshair' : 'default' }} onClick={click} data-testid="lane-picture">
            <img src={mediaUrl(picture.data)} alt="Newest picture from this camera" style={{ width: '100%' }} draggable={false} />
            <svg viewBox="0 0 1000 1000" preserveAspectRatio="none" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}>
              <defs><marker id="lane-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M0 0 10 5 0 10z" fill="#fff" /></marker></defs>
              {lanes.map((l, i) => <Shape key={i} lane={l} color={COLORS[i % COLORS.length]} active={i === at} />)}
            </svg>
          </div>
          <div className="card-sub" style={{ margin: '8px 0 12px' }} aria-live="polite">{hint}</div>
          {lane && (
            <Space wrap>
              <Input value={lane.name} maxLength={60} onChange={(e) => change({ name: e.target.value })} aria-label="Lane name" style={{ width: 180 }} />
              <Button type={step === 'area' ? 'primary' : 'default'} ghost={step === 'area'} onClick={() => setStep('area')}>Area</Button>
              <Button type={step === 'direction' ? 'primary' : 'default'} ghost={step === 'direction'} onClick={() => setStep('direction')}>Direction</Button>
              <Button icon={<UndoOutlined />} onClick={undo} disabled={step === 'area' ? !lane.polygon.length : !lane.direction}>Undo</Button>
              <Checkbox checked={lane.no_stopping} onChange={(e) => change({ no_stopping: e.target.checked })}>No stopping</Checkbox>
              <Popconfirm title={`Remove ${lane.name}?`} onConfirm={() => { setLanes(lanes.filter((_, i) => i !== at)); setAt(lanes.length > 1 ? 0 : -1); }}>
                <Button danger icon={<DeleteOutlined />}>Remove lane</Button>
              </Popconfirm>
            </Space>)}
        </>)}
    </Modal>
  );
};
export default LanesModal;
