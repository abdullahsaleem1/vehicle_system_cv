import { useState } from 'react';
import { Tabs, Table, Button, Modal, Form, Input, InputNumber, Select, Switch, Space, Popconfirm, Alert, ColorPicker, Tooltip } from 'antd';
import { message } from '../../utils/toast';
import { PlusOutlined, EditOutlined, DeleteOutlined, CheckCircleOutlined, CloudSyncOutlined, UndoOutlined, ClearOutlined, KeyOutlined, NodeIndexOutlined } from '@ant-design/icons';
import { Card, PageTop } from '../../components/ui/Card';
import { CameraStatusTag } from '../../components/ui/Tags';
import { ZonesMap, BoundaryPicker } from '../../components/maps/Maps';
import useDataStore from '../../store/dataStore';
import { useNow, useAction } from '../../hooks/useData';
import { zoneService, cameraService, gateService } from '../../services/dataService';
import { timeAgo } from '../../utils/format';
import { COLORS } from '../../theme';
import useAuthStore from '../../store/authStore';
import useRemote from '../../hooks/useRemote';
import DeviceKeysModal from './DeviceKeysModal';
import LanesModal from './LanesModal';
import { USE_MOCK_DATA } from '../../config';

const IP_RE = /^((25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(25[0-5]|2[0-4]\d|1?\d?\d)$/;
const STREAM_RE = /^(rtsp|rtmp|https?):\/\/.+/i;
// API mode also accepts a recorded video file on the backend laptop (used for the demo cameras)
const STREAM_OK = (v) => STREAM_RE.test(v || '') || (!USE_MOCK_DATA && /\.(mp4|avi|mkv|mov)$/i.test(v || ''));
const DIRECTIONS = { entry: 'Cars entering', exit: 'Cars leaving', both: 'Both (taken in turns)' };
const centroid = (b) => b.reduce((a, p) => [a[0] + p[0] / b.length, a[1] + p[1] / b.length], [0, 0]);

const Zones = () => {
  const zones = useDataStore((s) => s.zones);
  const cameras = useDataStore((s) => s.cameras);
  const [run, busy] = useAction();
  useNow(5000);
  const [sel, setSel] = useState('all');
  const [zoneEdit, setZoneEdit] = useState(null);
  const [camEdit, setCamEdit] = useState(null);
  const [keysFor, setKeysFor] = useState(null);
  const [lanesFor, setLanesFor] = useState(null);
  const [boundary, setBoundary] = useState([]);
  const [zColor, setZColor] = useState(COLORS.primary);
  const [verify, setVerify] = useState({ state: 'idle' }); // idle | checking | ok | fail
  const [zf] = Form.useForm();
  const [cf] = Form.useForm();
  const owner = useAuthStore((s) => s.user.role === 'super_admin');
  const societies = useRemote(() => (USE_MOCK_DATA ? [] : gateService.societies()));
  const gates = useRemote(() => (USE_MOCK_DATA ? [] : gateService.gates()));
  const camZone = Form.useWatch('zoneId', cf);
  const camGate = Form.useWatch('gateId', cf);
  const zoneGates = (gates.data || []).filter((g) => g.zone_id === camZone);

  // ------------------------------------------------ zones
  const openZone = (z) => {
    setZoneEdit(z);
    if (z === 'new') { setBoundary([]); setZColor(COLORS.primary); } else { setBoundary(z.boundary); setZColor(z.color); }
  };
  const zoneInitial = zoneEdit && zoneEdit !== 'new' ? { name: zoneEdit.name, area: zoneEdit.area, societyId: zoneEdit.societyId, ...zoneEdit.thresholds } : { speedLimit: 70, minConfidence: 70, cloneWindowMin: 15 };
  const camInitial = camEdit && camEdit !== 'new' ? { name: camEdit.name, zoneId: camEdit.zoneId, ip: camEdit.ip, streamUrl: camEdit.streamUrl, gateId: camEdit.gateId, gateDirection: camEdit.gateDirection || 'entry' } : { zoneId: sel !== 'all' ? sel : undefined, gateDirection: 'entry' };
  const saveZone = async (v) => {
    if (boundary.length < 3) { message.error('Draw the zone boundary on the map first (at least 3 points).'); return; }
    const data = { name: v.name, area: v.area, societyId: v.societyId, color: zColor, boundary, thresholds: { speedLimit: v.speedLimit, minConfidence: v.minConfidence, cloneWindowMin: v.cloneWindowMin } };
    const r = zoneEdit === 'new'
      ? await run(() => zoneService.create(data), { success: `${v.name} created`, key: 'zone' })
      : await run(() => zoneService.update(zoneEdit.id, data), { success: 'Zone updated', key: 'zone' });
    if (!r.ok) return;
    if (zoneEdit === 'new' && r.data) setSel(r.data);
    setZoneEdit(null);
  };

  // ------------------------------------------------ cameras
  const openCam = (c) => {
    setCamEdit(c);
    setVerify(c === 'new' ? { state: 'idle' } : { state: 'ok', msg: 'Existing camera' });
  };
  // UC-03: connectivity test before saving. API mode: the server opens the stream and reports resolution and frame rate.
  const runVerify = async () => {
    try { await cf.validateFields(['ip', 'streamUrl']); } catch { return; }
    const ip = cf.getFieldValue('ip') || '';
    setVerify({ state: 'checking' });
    if (!USE_MOCK_DATA) {
      try {
        const r = await cameraService.verify({ streamUrl: cf.getFieldValue('streamUrl') });
        if (r.reachable) setVerify({ state: 'ok', msg: `Stream reachable${r.width ? ` · ${r.width}×${r.height}` : ''}${r.fps ? ` · ${Math.round(r.fps)} fps` : ''}` });
        else setVerify({ state: 'fail', msg: r.detail || 'The stream could not be opened. Check the URL, network and credentials.' });
      } catch (e) { setVerify({ state: 'fail', msg: e.message }); }
      return;
    }
    await new Promise((r) => setTimeout(r, 1100));
    if (ip.startsWith('10.255.') || ip.endsWith('.0')) setVerify({ state: 'fail', msg: `Host ${ip} is unreachable. Check the camera's network and credentials.` });
    else setVerify({ state: 'ok', msg: 'Stream reachable · 1920×1080 · 25 fps' });
  };
  const saveCam = async (v) => {
    if (verify.state !== 'ok') { message.warning('Verify the camera connection before saving.'); return; }
    const z = zones.find((x) => x.id === v.zoneId);
    const atGate = USE_MOCK_DATA ? {} : { gateId: v.gateId || null, gateDirection: v.gateDirection };
    let r;
    if (camEdit === 'new') {
      const c = centroid(z.boundary); // demo placement inside the zone; a real installation supplies surveyed coordinates
      r = await run(() => cameraService.create({ name: v.name, zoneId: v.zoneId, ip: v.ip, streamUrl: v.streamUrl, ...atGate, lat: +(c[0] + (Math.random() - 0.5) * 0.02).toFixed(5), lng: +(c[1] + (Math.random() - 0.5) * 0.02).toFixed(5) }), { success: `${v.name} registered and streaming`, key: 'cam' });
    } else r = await run(() => cameraService.update(camEdit.id, { name: v.name, zoneId: v.zoneId, ip: v.ip, streamUrl: v.streamUrl, ...atGate }), { success: 'Camera updated', key: 'cam' });
    if (r.ok) setCamEdit(null);
  };

  const zoneCols = [
    { title: 'Zone', dataIndex: 'name', render: (v, z) => <span style={{ display: 'inline-flex', alignItems: 'center', gap: 10 }}><span style={{ width: 12, height: 12, borderRadius: 4, background: z.color }} /><b style={{ color: 'var(--text)' }}>{v}</b></span> },
    { title: 'Area', dataIndex: 'area' },
    { title: 'Cameras', render: (_, z) => cameras.filter((c) => c.zoneId === z.id).length, width: 90 },
    { title: 'Speed limit', render: (_, z) => `${z.thresholds.speedLimit} km/h`, width: 110 },
    { title: 'Min. confidence', render: (_, z) => `${z.thresholds.minConfidence}%`, width: 130 },
    { title: 'Clone window', render: (_, z) => `${z.thresholds.cloneWindowMin} min`, width: 120 },
    { title: '', width: 120, render: (_, z) => (
      <Space size={4} onClick={(e) => e.stopPropagation()}>
        <Button size="small" icon={<EditOutlined />} onClick={() => openZone(z)} aria-label={`Edit ${z.name}`} />
        <Popconfirm title={`Delete ${z.name}?`} onConfirm={() => run(() => zoneService.remove(z.id), { success: 'Zone deleted' })}><Button size="small" danger icon={<DeleteOutlined />} aria-label={`Delete ${z.name}`} /></Popconfirm>
      </Space>) },
  ];
  const zoneName = (id) => zones.find((z) => z.id === id)?.name || id;
  const camCols = [
    { title: 'Camera', dataIndex: 'id', width: 90, render: (v) => <b className="mono" style={{ color: 'var(--text)', fontSize: 12.5 }}>{v}</b> },
    { title: 'Name', dataIndex: 'name', render: (v, c) => <div>{v}<div className="card-sub" style={{ fontSize: 11 }}>{c.streamUrl}</div></div> },
    { title: 'Zone', dataIndex: 'zoneId', width: 90, render: zoneName },
    ...(USE_MOCK_DATA ? [] : [{ title: 'Gate', dataIndex: 'gateId', width: 130, render: (v, c) => (v ? <div>{gates.data?.find((g) => g.id === v)?.name}<div className="card-sub" style={{ fontSize: 11 }}>{DIRECTIONS[c.gateDirection]}</div></div> : <span className="card-sub">–</span>) }]),
    { title: 'IP', dataIndex: 'ip', width: 130 },
    { title: 'Status', dataIndex: 'status', width: 150, render: (v, c) => <div><CameraStatusTag status={v} /><div className="card-sub" style={{ fontSize: 11, marginTop: 3 }}>{v !== 'offline' ? `${c.fps} fps · ${timeAgo(c.lastSeen)}`
      : USE_MOCK_DATA ? <span style={{ color: 'var(--primary)' }}><CloudSyncOutlined /> {c.edgeCache} cached</span>
        : c.health === 'offline_caching' ? <span style={{ color: 'var(--primary)' }}><CloudSyncOutlined /> caching at the edge</span>
          : !c.enabled ? 'disabled' : c.lastSeen ? `last seen ${timeAgo(c.lastSeen)}` : 'never connected'}</div></div> },
    { title: USE_MOCK_DATA ? <Tooltip title="Simulate a network failure. The edge device keeps detecting offline and syncs when the camera returns.">Online</Tooltip>
      : <Tooltip title="A disabled camera is not monitored: its detections are refused.">Enabled</Tooltip>, width: 90, render: (_, c) => (
      <Switch checked={USE_MOCK_DATA ? c.status !== 'offline' : c.enabled} loading={busy === c.id} onChange={async (on) => {
        const r = await run(() => cameraService.setStatus(c.id, on ? 'online' : 'offline'), { key: c.id });
        if (!r.ok) return;
        // API mode: the switch enables or disables the camera; whether it is online comes from its worker's heartbeats
        if (USE_MOCK_DATA) message[on ? 'success' : 'warning'](on ? `${c.id} back online. Cached events synced.` : `${c.id} is offline. Edge caching started.`);
        else message[on ? 'success' : 'warning'](on ? `${c.id} enabled. It shows online once its camera worker connects.` : `${c.id} disabled. Its detections are no longer accepted.`);
      }} aria-label={`${USE_MOCK_DATA ? 'Toggle' : 'Enable or disable'} ${c.id}`} />) },
    { title: '', width: 176, render: (_, c) => (
      <Space size={4}>
        {!USE_MOCK_DATA && <Tooltip title={c.lanes.length ? `Lanes (${c.lanes.length})` : 'Lanes for behaviour alerts'}><Button size="small" type={c.lanes.length ? 'primary' : 'default'} ghost={c.lanes.length > 0} icon={<NodeIndexOutlined />} onClick={() => setLanesFor(c)} aria-label={`Lanes of ${c.id}`} /></Tooltip>}
        {!USE_MOCK_DATA && <Tooltip title="Device keys"><Button size="small" icon={<KeyOutlined />} onClick={() => setKeysFor(c)} aria-label={`Device keys for ${c.id}`} /></Tooltip>}
        <Button size="small" icon={<EditOutlined />} onClick={() => openCam(c)} aria-label={`Edit ${c.id}`} />
        <Popconfirm title={`Remove ${c.id}?`} onConfirm={() => run(() => cameraService.remove(c.id), { success: 'Camera removed' })}><Button size="small" danger icon={<DeleteOutlined />} aria-label={`Remove ${c.id}`} /></Popconfirm>
      </Space>) },
  ];

  return (
    <div>
      <PageTop title="Zones & Devices" sub="Define geographic zones with detection thresholds and register the cameras that cover them. New cameras start streaming into the Live Monitor immediately."
        right={<Select aria-label="Zone on the map" value={sel} onChange={setSel} style={{ width: 170 }} options={[{ value: 'all', label: 'All zones' }, ...zones.map((z) => ({ value: z.id, label: z.name }))]} />} />
      <Card style={{ marginBottom: 16, height: 'auto' }} padding={12}><ZonesMap zones={zones} cameras={cameras} selected={sel} height={320} /></Card>
      <Card>
        <Tabs items={[
          { key: 'zones', label: `Zones (${zones.length})`, children: (
            <>
              <div style={{ marginBottom: 14 }}><Button type="primary" icon={<PlusOutlined />} onClick={() => openZone('new')}>Create zone</Button></div>
              <Table rowKey="id" size="middle" columns={zoneCols} dataSource={zones} pagination={false} scroll={{ x: 800 }} onRow={(z) => ({ onClick: () => setSel(z.id), className: 'clickable-row' })} />
            </>) },
          { key: 'cameras', label: `Cameras (${cameras.length})`, children: (
            <>
              <div style={{ marginBottom: 14 }}><Button type="primary" icon={<PlusOutlined />} onClick={() => openCam('new')} disabled={!zones.length}>Register camera</Button></div>
              <Table rowKey="id" size="middle" columns={camCols} dataSource={cameras.filter((c) => sel === 'all' || c.zoneId === sel)} pagination={{ pageSize: 8, showSizeChanger: false }} scroll={{ x: 900 }} />
            </>) },
        ]} />
      </Card>

      {lanesFor && <LanesModal camera={lanesFor} onClose={() => setLanesFor(null)} />}
      {keysFor && <DeviceKeysModal camera={keysFor} onClose={() => setKeysFor(null)} />}

      <Modal open={!!zoneEdit} onCancel={() => setZoneEdit(null)} onOk={() => zf.submit()} title={zoneEdit === 'new' ? 'Create zone' : `Edit ${zoneEdit?.name}`} okText="Save zone" confirmLoading={busy === 'zone'} width={720} destroyOnHidden>
        <Form form={zf} layout="vertical" initialValues={zoneInitial} onFinish={saveZone} requiredMark={false} style={{ marginTop: 14 }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', columnGap: 14 }}>
            <Form.Item name="name" label="Zone name" rules={[{ required: true, message: 'Name is required' }]}><Input placeholder="Zone E" /></Form.Item>
            <Form.Item name="area" label="Area / description" rules={[{ required: true, message: 'Describe the area' }]}><Input placeholder="Multan - Cantt" /></Form.Item>
            {!USE_MOCK_DATA && owner && <Form.Item name="societyId" label="Society" extra="A zone needs a society before it can have gates."><Select placeholder="None" options={(societies.data || []).map((s) => ({ value: s.id, label: s.name }))} /></Form.Item>}
            <Form.Item name="speedLimit" label="Speed limit (km/h)" rules={[{ required: true }]}><InputNumber min={20} max={160} style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="minConfidence" label="Minimum plate confidence (%)" rules={[{ required: true }]}><InputNumber min={40} max={99} style={{ width: '100%' }} /></Form.Item>
            <Form.Item name="cloneWindowMin" label="Clone-detection window (min)" rules={[{ required: true }]}><InputNumber min={1} max={120} style={{ width: '100%' }} /></Form.Item>
            <Form.Item label="Map colour"><ColorPicker value={zColor} onChange={(c) => setZColor(c.toHexString())} /></Form.Item>
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', margin: '4px 0 8px' }}>
            <span style={{ color: 'var(--text-2)', fontSize: 13 }}>Boundary: click the map to add points ({boundary.length} placed)</span>
            <Space><Button size="small" icon={<UndoOutlined />} onClick={() => setBoundary(boundary.slice(0, -1))} disabled={!boundary.length}>Undo</Button><Button size="small" icon={<ClearOutlined />} onClick={() => setBoundary([])} disabled={!boundary.length}>Clear</Button></Space>
          </div>
          <BoundaryPicker value={boundary} onChange={setBoundary} color={zColor} height={280} />
        </Form>
      </Modal>

      <Modal open={!!camEdit} onCancel={() => setCamEdit(null)} onOk={() => cf.submit()} title={camEdit === 'new' ? 'Register camera' : `Edit ${camEdit?.id}`} okText={camEdit === 'new' ? 'Register camera' : 'Save'} okButtonProps={{ disabled: verify.state !== 'ok' }} confirmLoading={busy === 'cam'} destroyOnHidden>
        <Form form={cf} layout="vertical" initialValues={camInitial} onFinish={saveCam} requiredMark={false} style={{ marginTop: 14 }} onValuesChange={(c) => (c.ip !== undefined || c.streamUrl !== undefined) && setVerify({ state: 'idle' })}>
          <Form.Item name="name" label="Camera name" rules={[{ required: true, message: 'Name is required' }]}><Input placeholder="Canal Road Junction" /></Form.Item>
          <Form.Item name="zoneId" label="Zone" rules={[{ required: true, message: 'Assign a zone' }]}><Select onChange={() => cf.setFieldValue('gateId', undefined)} options={zones.map((z) => ({ value: z.id, label: `${z.name} - ${z.area}` }))} /></Form.Item>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', columnGap: 14 }}>
            <Form.Item name="ip" label="IP address" rules={[{ required: USE_MOCK_DATA, message: 'IP is required' }, { pattern: IP_RE, message: 'Enter a valid IPv4 address' }]}><Input placeholder="192.168.10.40" /></Form.Item>
            <Form.Item name="streamUrl" label="Stream URL" rules={[{ required: true, message: 'Stream URL is required' }, { validator: (_, v) => (!v || STREAM_OK(v) ? Promise.resolve() : Promise.reject(new Error(USE_MOCK_DATA ? 'Use rtsp://, rtmp:// or http(s)://' : 'Use rtsp://, rtmp://, http(s):// or a video file path'))) }]}><Input placeholder="rtsp://192.168.10.40:554/stream1" /></Form.Item>
          </div>
          {!USE_MOCK_DATA && zoneGates.length > 0 && (
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', columnGap: 14 }}>
              <Form.Item name="gateId" label="Gate it watches"><Select allowClear placeholder="Not a gate camera" options={zoneGates.map((g) => ({ value: g.id, label: g.name }))} /></Form.Item>
              {camGate && <Form.Item name="gateDirection" label="What it sees"><Select options={Object.entries(DIRECTIONS).map(([value, label]) => ({ value, label }))} /></Form.Item>}
            </div>)}
          <Button icon={verify.state === 'ok' ? <CheckCircleOutlined /> : undefined} loading={verify.state === 'checking'} onClick={runVerify}>Verify connection</Button>
          {verify.state === 'ok' && <Alert style={{ marginTop: 12 }} type="success" showIcon title={verify.msg} />}
          {verify.state === 'fail' && <Alert style={{ marginTop: 12 }} type="error" showIcon title="Connection failed" description={verify.msg} />}
          {verify.state === 'idle' && <div className="card-sub" style={{ marginTop: 10 }}>The camera can only be saved after the connection check passes.</div>}
        </Form>
      </Modal>
    </div>
  );
};

export default Zones;
