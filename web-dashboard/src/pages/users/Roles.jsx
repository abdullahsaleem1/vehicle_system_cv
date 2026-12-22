import { useState } from 'react';
import { Table, Checkbox, Button, Space, Tooltip } from 'antd';
import { Card, PageTop } from '../../components/ui/Card';
import useRemote from '../../hooks/useRemote';
import { useAction } from '../../hooks/useData';
import { settingsService } from '../../services/dataService';
import { ROLE_LABEL } from '../../data/constants';
import { LoadError } from '../gates/parts';

const same = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

// The permission matrix (FR-07). The server checks these on every request, so a change applies at once.
const Roles = () => {
  const { data, error, loading, reload } = useRemote(settingsService.roles);
  const [draft, setDraft] = useState({});       // role -> permissions, only for changed roles
  const [run, busy] = useAction();
  const roles = data?.roles || [];
  const now = (r) => draft[r.role] || r.permissions;
  const change = (r, perms) => setDraft((d) => {
    const next = { ...d, [r.role]: perms };
    if (same(perms, r.permissions)) delete next[r.role];
    return next;
  });
  const save = async () => {
    const r = await run(async () => { for (const [role, perms] of Object.entries(draft)) await settingsService.saveRole(role, perms); }, { success: 'Permissions saved', key: 'save' });
    await reload();
    if (r.ok) setDraft({});
  };
  const columns = [
    { title: 'Permission', dataIndex: 'label', fixed: 'left', width: 280, render: (v) => <span style={{ color: 'var(--text)' }}>{v}</span> },
    ...roles.map((r) => ({
      title: ROLE_LABEL[r.role] || r.role, key: r.role, width: 105, align: 'center',
      render: (_, p) => {
        const reserved = p.owner_only && r.role !== 'super_admin';
        const locked = r.locked.includes(p.key);
        const box = <Checkbox checked={now(r).includes(p.key)} disabled={reserved || locked} aria-label={`${ROLE_LABEL[r.role]}: ${p.label}`}
          onChange={(e) => change(r, e.target.checked ? [...now(r), p.key] : now(r).filter((x) => x !== p.key))} />;
        return reserved || locked ? <Tooltip title={reserved ? 'It affects every society, so only the super admin can have it' : 'The super admin always keeps this'}><span>{box}</span></Tooltip> : box;
      },
    })),
  ];
  const dirty = Object.keys(draft).length > 0;
  const custom = roles.some((r) => !same(now(r), r.defaults));
  return (
    <div>
      <PageTop title="Role Permissions" sub="What each role may do. The server checks this on every request, so changes apply at once. Menus update the next time a person signs in or reloads the page."
        right={(
          <Space wrap>
            <Button disabled={!custom} onClick={() => setDraft(Object.fromEntries(roles.filter((r) => !same(r.defaults, r.permissions)).map((r) => [r.role, r.defaults])))}>Use defaults</Button>
            <Button disabled={!dirty} onClick={() => setDraft({})}>Undo</Button>
            <Button type="primary" disabled={!dirty} loading={busy === 'save'} onClick={save}>Save changes</Button>
          </Space>)} />
      <Card>
        <LoadError error={error} reload={reload} />
        <Table rowKey="key" size="small" loading={loading} columns={columns} dataSource={data?.permissions || []} pagination={false} scroll={{ x: 1010 }} />
      </Card>
    </div>
  );
};

export default Roles;
