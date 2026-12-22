import { Modal, Form, Input, Select } from 'antd';
import useDataStore from '../../store/dataStore';
import { caseService } from '../../services/dataService';
import { useAction } from '../../hooks/useData';
import useAuthStore from '../../store/authStore';
import { CASE_TYPES, PRIORITIES } from '../../data/constants';
import { worksIn } from '../../utils/access';

// Create-case dialog shared by Cases, Alerts and Citizen Reports (UC-05).
const CaseFormModal = ({ open, onClose, prefill = {}, onCreated }) => {
  const [form] = Form.useForm();
  const user = useAuthStore((s) => s.user);
  const zones = useDataStore((s) => s.zones);
  const users = useDataStore((s) => s.users);
  const [run, busy] = useAction();
  const officersIn = (zoneId) => users.filter((u) => u.role === 'officer' && u.active && (!zoneId || worksIn(u, zoneId)));
  const initial = { priority: 'Medium', type: 'Other', zoneId: user.zoneId || (zones.length === 1 ? zones[0].id : undefined), ...prefill };
  // a suggested type this deployment does not have (the API has fewer types than the demo data) falls back to Other,
  // so the form shows exactly what will be saved
  if (!CASE_TYPES.includes(initial.type)) initial.type = 'Other';

  const submit = async (v) => {
    const r = await run(() => caseService.create({ ...v, linkedAlertIds: prefill.linkedAlertIds, linkedReportIds: prefill.linkedReportIds, source: prefill.source }),
      { success: (id) => `${id} created${v.assignedTo ? ' and assigned' : ''}` });
    if (!r.ok) return;
    onCreated?.(r.data);
    onClose();
  };

  return (
    <Modal open={open} onCancel={onClose} onOk={() => form.submit()} title="Create investigation case" okText="Create case" confirmLoading={!!busy} destroyOnHidden width={600}>
      <Form form={form} layout="vertical" initialValues={initial} onFinish={submit} requiredMark={false} style={{ marginTop: 16 }}>
        <Form.Item name="title" label="Case title" rules={[{ required: true, message: 'Give the case a title' }]}><Input placeholder="e.g. Stolen vehicle, Saddar" /></Form.Item>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', columnGap: 14 }}>
          <Form.Item name="type" label="Case type" rules={[{ required: true }]}><Select options={CASE_TYPES.map((t) => ({ value: t }))} /></Form.Item>
          <Form.Item name="priority" label="Priority" rules={[{ required: true }]}><Select options={PRIORITIES.map((t) => ({ value: t }))} /></Form.Item>
          <Form.Item name="zoneId" label="Zone" rules={[{ required: true, message: 'Select a zone' }]}>
            <Select disabled={zones.length === 1} placeholder="Select zone" onChange={() => form.setFieldValue('assignedTo', undefined)} options={zones.map((z) => ({ value: z.id, label: `${z.name} - ${z.area}` }))} />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(a, b) => a.zoneId !== b.zoneId}>
            {({ getFieldValue }) => (
              <Form.Item name="assignedTo" label="Assign to officer (optional)">
                <Select allowClear placeholder="Assign later" options={officersIn(getFieldValue('zoneId')).map((o) => ({ value: o.id, label: o.name }))} />
              </Form.Item>
            )}
          </Form.Item>
        </div>
        <Form.Item name="description" label="Description"><Input.TextArea rows={4} placeholder="What happened and what needs to be established?" /></Form.Item>
      </Form>
    </Modal>
  );
};
export default CaseFormModal;
