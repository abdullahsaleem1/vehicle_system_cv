import { useState } from 'react';
import { Form, Input, Button, Popconfirm } from 'antd';
import { EditOutlined } from '@ant-design/icons';
import { detectionService } from '../../services/dataService';
import { useAction } from '../../hooks/useData';
import { plateRules } from '../../pages/gates/parts';

// FR-16: staff type the plate they see in the picture. The server then moves the alerts and the gate log to it.
const PlateCorrection = ({ det }) => {
  const [open, setOpen] = useState(false);
  const [run, busy] = useAction();
  const [form] = Form.useForm();
  if (!open) return <Button size="small" type="link" icon={<EditOutlined />} onClick={() => setOpen(true)}>{det.plate ? 'Wrong plate? Correct it' : 'Type the plate'}</Button>;
  const save = async () => {
    const { plate } = await form.validateFields();
    const r = await run(() => detectionService.correctPlate(det.id, plate), { success: 'Plate corrected. Alerts and the gate log were updated.' });
    if (r.ok) setOpen(false);
  };
  return (
    <Form form={form} layout="inline" style={{ justifyContent: 'center', marginTop: 12, rowGap: 8 }} initialValues={{ plate: det.plate }}>
      <Form.Item name="plate" rules={plateRules}><Input autoFocus aria-label="Correct plate" placeholder="LEA-1234" style={{ width: 150 }} /></Form.Item>
      <Popconfirm title="Save this plate?" description="Alerts for the wrong plate are closed, and the rules run again for the new one." onConfirm={save}>
        <Button type="primary" loading={!!busy}>Save</Button>
      </Popconfirm>
      <Button type="text" onClick={() => setOpen(false)}>Cancel</Button>
    </Form>
  );
};
export default PlateCorrection;
