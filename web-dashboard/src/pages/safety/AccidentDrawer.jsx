import { useState } from 'react';
import { Alert, Button, Drawer, Image, InputNumber, Input, Space, Spin } from 'antd';
import { EnvironmentOutlined, FolderAddOutlined, PhoneOutlined } from '@ant-design/icons';
import { Pill } from '../../components/ui/Card';
import { VehicleChip } from '../../components/ui/Tags';
import CaseFormModal from '../../components/common/CaseFormModal';
import DetectionDrawer from '../../components/common/DetectionDrawer';
import { useAction, useLookups, useRoleNav, useScoped } from '../../hooks/useData';
import useRemote from '../../hooks/useRemote';
import { safetyService } from '../../services/dataService';
import { mediaUrl } from '../../services/backend';
import { can } from '../../utils/access';
import { fmtDateTime } from '../../utils/format';
import { LoadError } from '../gates/parts';

const Head = ({ children, sub }) => <div style={{ margin: '22px 0 6px' }}><div className="card-title" style={{ fontSize: 15 }}>{children}</div>{sub && <div className="card-sub">{sub}</div>}</div>;
// The close-ups are one wide picture: the same place before, during and after. It gets a full row, above the others.
const wideFirst = (e) => {
  if (e.target.naturalWidth > 2.2 * e.target.naturalHeight) e.target.closest('.ant-image')?.classList.add('accident-wide');
};
const clock = (ms) => new Date(ms).toLocaleTimeString('en-GB');

const Seen = ({ d, onOpen, note }) => (
  <div className="accident-row">
    <span><VehicleChip color={d.color} type={d.type} name={d.name} /> <span className="plate-text">{d.plate || ''}</span><span className="card-sub" style={{ display: 'block' }}>{d.cameraName} at {clock(d.ts)}{note}</span></span>
    <Button size="small" onClick={() => onOpen(d)}>View</Button>
  </div>
);

const Response = ({ a, onDone }) => {
  const [run, busy] = useAction();
  const [injured, setInjured] = useState(a.response.injured ?? null);
  const [note, setNote] = useState(a.response.note || '');
  const { outcome, called_1122_at: calledAt, called_1122_by: calledBy } = a.response;
  const send = async (d, success, key) => { const r = await run(() => safetyService.respond(a.id, d), { success, key }); if (r.ok) onDone(); };
  const closed = a.status === 'Closed';
  return (
    <div className="panel" style={{ padding: 16, borderColor: outcome || closed ? undefined : 'var(--danger-border)' }}>
      <div className="card-title" style={{ fontSize: 15, marginBottom: 10 }}>What to do now</div>
      <Space wrap>
        <Button danger type={calledAt ? 'default' : 'primary'} icon={<PhoneOutlined />} href="tel:1122">Call 1122</Button>
        {calledAt ? <span className="card-sub">{calledBy} called 1122 at {clock(Date.parse(calledAt))}</span>
          : <Button loading={busy === 'call'} onClick={() => send({ called_1122: true }, 'Saved: 1122 was called', 'call')}>I have called 1122</Button>}
      </Space>
      {!outcome && !closed && (
        <div style={{ marginTop: 14 }}>
          <div className="card-sub" style={{ marginBottom: 8 }}>Is it a real accident? Look at the pictures, the live camera, or send an officer.</div>
          <Space wrap>
            <Button type="primary" loading={busy === 'yes'} onClick={() => send({ outcome: 'confirmed' }, 'Accident confirmed', 'yes')}>Yes, it is an accident</Button>
            <Button loading={busy === 'no'} onClick={() => send({ outcome: 'false_alarm' }, 'Closed as a false alarm', 'no')}>No, false alarm</Button>
          </Space>
        </div>
      )}
      {outcome && <div style={{ marginTop: 12 }}><Pill tone={outcome === 'confirmed' ? 'danger' : 'neutral'}>{outcome === 'confirmed' ? 'Confirmed' : 'False alarm'}</Pill> <span className="card-sub">by {a.response.decided_by}</span></div>}
      {outcome !== 'false_alarm' && (
        <div style={{ display: 'flex', gap: 8, marginTop: 14, flexWrap: 'wrap' }}>
          <InputNumber min={0} max={100} value={injured} onChange={setInjured} placeholder="Injured" aria-label="Number of injured people" style={{ width: 100 }} />
          <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} placeholder="What happened, who is on the way" aria-label="Note" style={{ flex: 1, minWidth: 180 }} />
          <Button loading={busy === 'note'} disabled={injured == null && !note.trim()} onClick={() => send({ injured, note: note.trim() || null }, 'Saved', 'note')}>Save</Button>
        </div>
      )}
    </div>
  );
};

const Body = ({ id, onClose }) => {
  const { user, alerts } = useScoped();
  const { zoneName } = useLookups();
  const go = useRoleNav();
  const [seen, setSeen] = useState(null);
  const [newCase, setNewCase] = useState(false);
  // loads again when the camera adds a plate, a picture or a vehicle that drove away
  const live = alerts.find((a) => a.id === id);
  const { data: a, error, loading, reload } = useRemote(() => safetyService.accident(id), [id, live?.details, live?.status]);
  if (!a) return loading ? <div style={{ textAlign: 'center', padding: 60 }}><Spin /></div> : <LoadError error={error} reload={reload} />;
  const pictures = a.pictures.length ? a.pictures : [a.snapshot].filter(Boolean);
  const plates = a.vehicles.map((v) => v.plate).filter(Boolean);
  return (
    <>
      <Image.PreviewGroup><div className="accident-strip" style={pictures.length === 1 ? { gridTemplateColumns: '1fr' } : undefined}>{pictures.map((p, i) => <Image key={p} src={mediaUrl(p)} alt={`Picture ${i + 1} of ${pictures.length}, in time order`} onLoad={wideFirst} />)}</div></Image.PreviewGroup>
      <div style={{ marginBottom: 14 }}>
        <b style={{ fontSize: 16 }}>{a.reason}</b>
        <div className="card-sub">{zoneName(a.zoneId)} · {fmtDateTime(a.occurredAt)}
          {a.lat != null && <> · <a href={`https://www.google.com/maps/dir/?api=1&destination=${a.lat},${a.lng}`} target="_blank" rel="noreferrer"><EnvironmentOutlined /> Directions</a></>}</div>
      </div>
      {can(user, 'alerts.act') && <Response key={a.id} a={a} onDone={reload} />}

      <Head sub="Left the scene means the camera saw it drive away. It is a lead, not proof.">Vehicles in the accident</Head>
      {a.vehicles.length === 0 && <div className="card-sub">The camera could not follow the vehicles.</div>}
      {a.vehicles.map((v) => (
        <div className="accident-row" key={v.track}>
          <span><VehicleChip color={v.color} type={v.type} name={v.name} /><span className="card-sub" style={{ display: 'block' }}>{v.plate ? <a className="plate-text" onClick={() => go(`vehicle-tracking?q=${v.plate}`)}>{v.plate}</a> : 'Plate not read'}</span></span>
          {v.left ? <Pill tone="danger">Left the scene{v.leftAfter != null ? ` after ${Math.round(v.leftAfter)} s` : ''}</Pill> : v.left === false ? <Pill tone="success">Stayed</Pill> : <Pill tone="neutral">Not known yet</Pill>}
        </div>
      ))}

      {a.leads.length > 0 && <><Head sub="These look like a vehicle that left with an unread plate. Compare the pictures before you act.">May be the vehicle that left</Head>
        {a.leads.map((d) => <Seen key={d.id} d={d} onOpen={setSeen} note={` · ${Math.round(d.similarity * 100)}% alike`} />)}</>}
      {a.seenAfter.length > 0 && <><Head sub="Other cameras nearby in the next 10 minutes. The vehicles of this accident come first.">Seen after the accident</Head>
        {a.seenAfter.slice(0, 15).map((d) => <Seen key={d.id} d={d} onOpen={setSeen} note={d.involved ? ' · was in this accident' : d.km != null ? ` · ${d.km} km away` : ''} />)}</>}
      {a.witnesses.length > 0 && <><Head sub="Passed the same camera from 2 minutes before to 10 minutes after.">Possible witnesses</Head>
        {a.witnesses.slice(0, 15).map((d) => <Seen key={d.id} d={d} onOpen={setSeen} />)}</>}

      {can(user, 'cases.manage') && a.response.outcome !== 'false_alarm' && (
        <div style={{ marginTop: 22 }}>
          {a.caseId ? <Button onClick={() => go(`cases/${a.caseId}`)}>Open the case</Button> : <Button icon={<FolderAddOutlined />} onClick={() => setNewCase(true)}>Open a case</Button>}
        </div>
      )}
      <CaseFormModal open={newCase} onClose={() => setNewCase(false)} onCreated={(c) => { onClose(); go(`cases/${c}`); }}
        prefill={{ title: a.reason, type: 'Traffic violation', priority: 'High', zoneId: a.zoneId, linkedAlertIds: [a.id], description: `${a.reason}, ${fmtDateTime(a.occurredAt)}.${plates.length ? ` Vehicles: ${plates.join(', ')}.` : ''}`, source: `From alert ${a.id}` }} />
      <DetectionDrawer det={seen} onClose={() => setSeen(null)} />
      {error && <Alert type="warning" showIcon title={error.message} style={{ marginTop: 12 }} />}
    </>
  );
};

// One accident: the pictures, what staff should do, and which vehicles were there.
const AccidentDrawer = ({ id, onClose }) => (
  <Drawer open={!!id} onClose={onClose} size={620} title="Accident" destroyOnHidden>{id && <Body key={id} id={id} onClose={onClose} />}</Drawer>
);
export default AccidentDrawer;
