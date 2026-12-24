import { useEffect, useState } from 'react';
import { Button, Descriptions, Drawer, Input, Modal, Space, Spin } from 'antd';
import { CheckOutlined, CloseOutlined, EnvironmentOutlined, PhoneOutlined, SearchOutlined } from '@ant-design/icons';
import { IncidentMap } from '../maps/Maps';
import { Pill } from '../ui/Card';
import useRemote from '../../hooks/useRemote';
import { useAction, useNow, useRoleNav, useScoped } from '../../hooks/useData';
import { alertService, sosService } from '../../services/dataService';
import { can } from '../../utils/access';
import { fmtDateTime, timeAgo } from '../../utils/format';

const SOUND_EVERY = 6000;

// Two short tones. A control room does not always look at the screen.
const ring = () => {
  try {
    const audio = new AudioContext();
    [0, 0.25].forEach((start, i) => {
      const tone = audio.createOscillator();
      const volume = audio.createGain();
      volume.gain.value = 0.15;
      tone.frequency.value = i ? 660 : 880;
      tone.connect(volume).connect(audio.destination);
      tone.start(audio.currentTime + start);
      tone.stop(audio.currentTime + start + 0.2);
    });
    setTimeout(() => audio.close(), 1000);
  } catch { /* the browser allows no sound before the first click */ }
};

const Call = ({ alert, onClose }) => {
  const now = useNow(5000);
  const { data: call, error } = useRemote(() => sosService.get(alert.details.sos_id), [alert.id, alert.status, now]);
  const { cameras, user } = useScoped();
  const [run, busy] = useAction();
  const go = useRoleNav();
  const [closing, setClosing] = useState(null);      // the outcome being written
  if (!call) return error ? <p>{error.message}</p> : <div style={{ textAlign: 'center', padding: 40 }}><Spin /></div>;
  const near = cameras.filter((c) => call.lat != null && Math.abs(c.lat - call.lat) < 0.012 && Math.abs(c.lng - call.lng) < 0.012);
  const search = async () => {
    const r = await run(() => sosService.incident(call.id), { key: 'search' });
    if (r.ok) { onClose(); go(`incidents/${r.data.id}`); }
  };
  const close = async () => {
    const r = await run(() => alertService.dismiss(alert.id, closing.trim()), { success: 'Call closed', key: 'close' });
    if (r.ok) onClose();
  };
  return (
    <>
      {call.lat != null ? <IncidentMap point={[call.lat, call.lng]} radius={Math.max(150, call.accuracy_m || 0)} cameras={near} height={260} />
        : <p><b>The phone gave no location.</b> Ring the caller.</p>}
      <Space wrap style={{ margin: '14px 0' }}>
        {alert.status !== 'Acknowledged' && <Button type="primary" danger icon={<CheckOutlined />} loading={busy === 'ack'} onClick={() => run(() => alertService.acknowledge(alert.id), { success: 'The caller sees that help is coming', key: 'ack' })}>I am on it</Button>}
        {call.caller_phone && <Button icon={<PhoneOutlined />} href={`tel:${call.caller_phone}`}>{call.caller_phone}</Button>}
        {call.lat != null && <Button icon={<EnvironmentOutlined />} target="_blank" rel="noreferrer" href={`https://www.google.com/maps/dir/?api=1&destination=${call.lat},${call.lng}`}>Directions</Button>}
        {call.lat != null && can(user, 'vehicles.search') && <Button icon={<SearchOutlined />} loading={busy === 'search'} onClick={search}>Vehicles nearby</Button>}
      </Space>
      {call.safe && <p><Pill tone="warning">The caller says they are safe</Pill> <span className="card-sub">Check before you close it. Someone else may hold the phone.</span></p>}
      <Descriptions column={1} size="small" bordered styles={{ label: { width: 130 } }}>
        <Descriptions.Item label="Caller">{call.caller_name}</Descriptions.Item>
        {call.caller_home && <Descriptions.Item label="Lives at">{call.caller_home}</Descriptions.Item>}
        <Descriptions.Item label="Place">{call.place}{call.accuracy_m != null && <div className="card-sub">Accurate to {Math.round(call.accuracy_m)} m, updated {timeAgo(Date.parse(call.located_at))}</div>}</Descriptions.Item>
        {call.note && <Descriptions.Item label="Note">{call.note}</Descriptions.Item>}
        <Descriptions.Item label="Called">{fmtDateTime(Date.parse(call.created_at))}</Descriptions.Item>
        <Descriptions.Item label="Answered">{call.accepted_at ? `${call.accepted_by_name}, ${fmtDateTime(Date.parse(call.accepted_at))}` : 'Not yet'}</Descriptions.Item>
      </Descriptions>
      {alert.status === 'Acknowledged' && <Button style={{ marginTop: 16 }} icon={<CloseOutlined />} onClick={() => setClosing('')}>Close the call</Button>}
      <Modal open={closing !== null} title={`Close ${call.reference}`} okText="Close the call" okButtonProps={{ disabled: !closing?.trim() }} confirmLoading={busy === 'close'} onOk={close} onCancel={() => setClosing(null)}>
        <Input.TextArea rows={3} maxLength={500} value={closing ?? ''} onChange={(e) => setClosing(e.target.value)} aria-label="What was done" placeholder="What was done, and is the caller safe?" />
      </Modal>
    </>
  );
};

// Stays on top of every page while a citizen's call for help is open.
const SosBar = () => {
  const { alerts, user } = useScoped();
  useNow(15000);
  const [open, setOpen] = useState(null);
  const calls = can(user, 'alerts.act') ? alerts.filter((a) => a.type === 'sos' && a.status !== 'Closed') : [];
  const waiting = calls.some((a) => a.status !== 'Acknowledged');
  useEffect(() => {
    if (!waiting) return undefined;
    ring();
    const t = setInterval(ring, SOUND_EVERY);
    return () => clearInterval(t);
  }, [waiting]);
  const shown = calls.find((a) => a.id === open);
  return (
    <>
      {calls.map((a) => (
        <div key={a.id} className={`sos-bar${a.status === 'Acknowledged' ? ' answered' : ''}`} role="alert">
          <span><b>{a.reason}</b> · {timeAgo(a.ts)} · {a.status === 'Acknowledged' ? 'someone is on it' : 'nobody has answered'}{a.details.caller_safe ? ' · caller says they are safe' : ''}</span>
          <Button size="small" onClick={() => setOpen(a.id)}>Open</Button>
        </div>
      ))}
      <Drawer open={!!shown} onClose={() => setOpen(null)} size={520} title={shown?.reason} destroyOnHidden>{shown && <Call alert={shown} onClose={() => setOpen(null)} />}</Drawer>
    </>
  );
};
export default SosBar;
