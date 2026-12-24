/* eslint-disable react-refresh/only-export-components */
import { Form, Input, Modal, Select } from 'antd';
import { IncidentMap } from '../../components/maps/Maps';
import { useAction, useScoped } from '../../hooks/useData';
import { incidentService } from '../../services/dataService';

export const KINDS = { robbery: 'Robbery', theft: 'Theft', hit_and_run: 'Hit and run', accident: 'Accident', harassment: 'Harassment', other: 'Other' };
export const LEVELS = { high: ['Look first', 'danger'], medium: ['Worth a look', 'warning'], low: ['Was nearby', 'neutral'] };

// "2026-12-23T04:30" in the clock of this computer, which is what <input type="datetime-local"> reads and writes
export const localInput = (ms) => { const d = new Date(ms); return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16); };

const Place = ({ value, onChange, cameras, zones }) => (
  <>
    <IncidentMap point={value} cameras={cameras} zones={zones} onPick={onChange} height={260} />
    <div className="card-sub" style={{ marginTop: 6 }}>{value ? `${value[0].toFixed(5)}, ${value[1].toFixed(5)}` : 'Click the map where it happened. The dots are cameras.'}</div>
  </>
);

// Record an incident, or correct one (`incident`)
export const IncidentForm = ({ open, incident, onClose, onSaved }) => {
  const [form] = Form.useForm();
  const { cameras, zones } = useScoped();
  const [run, busy] = useAction();
  const start = incident ? { kind: incident.kind, when: localInput(Date.parse(incident.occurred_at)), place: [incident.lat, incident.lng], address: incident.address, description: incident.description }
    : { kind: 'robbery', when: undefined };
  const save = async ({ when, place, ...rest }) => {
    const body = { ...rest, address: rest.address || null, occurred_at: new Date(when).toISOString(), lat: place[0], lng: place[1] };
    const r = await run(() => (incident ? incidentService.update(incident.id, body) : incidentService.create(body)), { success: incident ? 'Incident corrected' : (i) => `${i.reference} recorded` });
    if (r.ok) onSaved(r.data);
  };
  return (
    <Modal open={open} onCancel={onClose} onOk={() => form.submit()} okText={incident ? 'Save' : 'Record and find vehicles'} confirmLoading={!!busy} destroyOnHidden width={640}
      title={incident ? `Correct ${incident.reference}` : 'Record an incident'}>
      <Form form={form} layout="vertical" initialValues={start} onFinish={save} requiredMark={false} style={{ marginTop: 16 }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', columnGap: 14 }}>
          <Form.Item name="kind" label="What happened"><Select options={Object.entries(KINDS).map(([value, label]) => ({ value, label }))} /></Form.Item>
          <Form.Item name="when" label="When" rules={[{ required: true, message: 'Enter the date and time' },
            { validator: (_, v) => (!v || new Date(v) <= new Date() ? Promise.resolve() : Promise.reject(new Error('This time is in the future'))) }]}>
            <Input type="datetime-local" />
          </Form.Item>
        </div>
        <Form.Item name="place" label="Where" rules={[{ required: true, message: 'Click the place on the map' }]}><Place cameras={cameras} zones={zones} /></Form.Item>
        <Form.Item name="address" label="Address (optional)"><Input maxLength={300} placeholder="House 12, Street 4" /></Form.Item>
        <Form.Item name="description" label="Details" rules={[{ required: true, min: 5, whitespace: true, message: 'Write in a few words what happened' }]}>
          <Input.TextArea rows={3} maxLength={2000} placeholder="Who reported it, and what they saw" />
        </Form.Item>
      </Form>
    </Modal>
  );
};
