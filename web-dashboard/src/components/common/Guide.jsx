import { useMemo, useState } from 'react';
import { Input, Collapse, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { GUIDE } from '../../data/guide';
import useAuthStore from '../../store/authStore';

// The guide with its search. `page` is the part that comes first and is open.
const Guide = ({ page }) => {
  const user = useAuthStore((s) => s.user);
  const [q, setQ] = useState('');
  const items = useMemo(() => GUIDE.filter((g) => user.permissions?.[g.module] && (!q || `${g.title} ${g.body.join(' ')}`.toLowerCase().includes(q.toLowerCase().trim())))
    .sort((a, b) => (b.module === page) - (a.module === page)), [user, q, page]);
  return (
    <>
      <Input allowClear size="large" prefix={<SearchOutlined />} placeholder="Search the guide (e.g. escalate, evidence, OTP)" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 460, marginBottom: 18 }} />
      {items.length === 0 ? <Empty description="Nothing matches your search" /> : (
        <Collapse accordion defaultActiveKey={items[0].module} items={items.map((g) => ({ key: g.module, label: <span style={{ color: 'var(--text)', fontWeight: 500 }}>{g.title}</span>, children: <div className="help-body"><ul>{g.body.map((b) => <li key={b}>{b}</li>)}</ul></div> }))} />
      )}
    </>
  );
};

export default Guide;
