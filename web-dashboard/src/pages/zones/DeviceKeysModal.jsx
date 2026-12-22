import { useEffect, useState } from 'react';
import { Modal, Table, Button, Input, Popconfirm, Alert, Space, Tag, Typography } from 'antd';
import { cameraService } from '../../services/dataService';
import { useAction } from '../../hooks/useData';
import { timeAgo } from '../../utils/format';

// Keys for the worker or edge box behind one camera. A key works for this camera only and is shown once.
const DeviceKeysModal = ({ camera, onClose }) => {
  const [keys, setKeys] = useState(null);
  const [label, setLabel] = useState('');
  const [created, setCreated] = useState(null);
  const [run, busy] = useAction();

  useEffect(() => {
    let current = true;
    cameraService.deviceKeys(camera.id).then((k) => { if (current) setKeys(k); }).catch(() => { if (current) setKeys([]); });
    return () => { current = false; };
  }, [camera.id]);

  const create = async () => {
    const r = await run(() => cameraService.createDeviceKey(camera.id, label.trim()), { key: 'create' });
    if (!r.ok) return;
    setCreated(r.data.key);
    setKeys((k) => [r.data, ...(k || [])]);
    setLabel('');
  };
  const revoke = async (id) => {
    const r = await run(() => cameraService.revokeDeviceKey(camera.id, id), { success: 'Key revoked', key: id });
    if (r.ok) setKeys((k) => k.map((x) => (x.id === id ? r.data : x)));
  };

  return (
    <Modal open onCancel={onClose} footer={<Button onClick={onClose}>Close</Button>} title={`Device keys: ${camera.name}`} width={680}>
      <p className="card-sub">The worker or edge box behind this camera signs in with a key. Set it as IVVSP_INGEST_TOKEN on that machine. A key works for this camera only.</p>
      <Space.Compact style={{ width: '100%', marginBottom: 14 }}>
        <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Where it is used, e.g. Main gate edge box" maxLength={100} aria-label="Key label" />
        <Button type="primary" onClick={create} disabled={label.trim().length < 2} loading={busy === 'create'}>Create key</Button>
      </Space.Compact>
      {created && <Alert type="warning" showIcon style={{ marginBottom: 14 }} title="Copy this key now. It is not shown again."
        description={<Typography.Text code copyable style={{ wordBreak: 'break-all' }}>{created}</Typography.Text>} />}
      <Table rowKey="id" size="small" loading={!keys} dataSource={keys || []} pagination={false} columns={[
        { title: 'Label', dataIndex: 'label' },
        { title: 'Created', dataIndex: 'created_at', render: (v) => timeAgo(Date.parse(v)) },
        { title: 'Last used', dataIndex: 'last_used_at', render: (v) => (v ? timeAgo(Date.parse(v)) : 'never') },
        { title: '', width: 110, render: (_, k) => (k.revoked_at ? <Tag>Revoked</Tag>
          : <Popconfirm title="Revoke this key? The device stops reporting at once." onConfirm={() => revoke(k.id)}>
            <Button size="small" danger loading={busy === k.id}>Revoke</Button></Popconfirm>) },
      ]} />
    </Modal>
  );
};

export default DeviceKeysModal;
