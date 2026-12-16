import { useMemo, useState } from 'react';
import { Input, Collapse, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { Card, PageTop } from '../../components/ui/Card';
import useAuthStore from '../../store/authStore';

// NFR-15: searchable in-app guide. Sections are shown only for modules the signed-in role can open.
const GUIDE = [
  { module: 'dashboard', title: 'Reading your dashboard', body: ['The summary cards at the top show live totals and update as events arrive. Click any card to jump to that module.', 'Vehicle colour and body type are classified automatically for every detection. Click a plate read to see the full record and the vehicle\'s path across cameras.'] },
  { module: 'live-monitor', title: 'Using the Live Monitor', body: ['Boxes appear on a camera tile when it reads a plate. Red boxes mean a watchlist match or suspected clone.', 'Use Pause to freeze the screen while you read an event. Recording continues in the background.', 'If the connection drops the monitor reconnects automatically every 5 seconds. Offline cameras keep detecting on their edge hardware and sync when they return.', 'Detections below the zone\'s minimum confidence are discarded and counted, never shown.'] },
  { module: 'alerts', title: 'Handling alerts', body: ['Red alerts are high severity (watchlist, stolen, clone), amber are medium (speed) and blue are low (plate anomalies).', 'Acknowledge an alert to take ownership. Alerts nobody acknowledges within 30 minutes are escalated to the super administrator automatically.', 'Dismiss only with a reason. Link an alert to a case to track the investigation.'] },
  { module: 'cases', title: 'Working with cases', body: ['A case moves Open, In Progress, Under Review, Closed. Zone admins create and assign cases, officers investigate, the super admin reviews and closes.', 'Officers must add at least one note or piece of evidence before submitting for review.', 'Evidence accepts JPEG, PNG, MP4, MP3 and PDF up to 20 MB. You can also link detection events and citizen reports.', 'Use Summary PDF for a printable record of the case and its timeline.'] },
  { module: 'reports', title: 'Citizen reports', body: ['Reports arrive from the mobile app. Each is cross-referenced with surveillance sightings and the watchlist.', 'Lost or stolen plate claims flag the plate on the watchlist automatically. Reject unverified claims to remove the flag.'] },
  { module: 'watchlist', title: 'Managing the watchlist', body: ['Plates use the Pakistani format, for example LHR-1234 or LEA-21-1234. Duplicate active plates are rejected.', 'Set an expiry date to stop alerts automatically, and assign a responsible officer to be notified on every sighting.'] },
  { module: 'vehicle-tracking', title: 'Tracking a vehicle', body: ['Search by plate or Re-ID. The path map joins each sighting in time order.', 'The clone check flags a plate seen with different colours or body types, or in two zones within minutes of each other. Treat it as a lead, not proof.'] },
  { module: 'zones', title: 'Zones and cameras', body: ['Click the map to draw a zone boundary, then set its speed limit and confidence threshold.', 'A camera must pass the connection check before it can be saved. Use the Online switch to simulate an outage and watch edge caching and sync.'] },
  { module: 'audit-logs', title: 'Audit logs', body: ['Every sign-in, edit, export and configuration change is recorded and cannot be altered. Filter by date, user or action and export to CSV or PDF.', 'Super admins can verify the hash chain to prove the log has not been tampered with.'] },
  { module: 'privacy', title: 'Privacy and compliance', body: ['The access matrix decides which modules each role can open. Changes apply at that role\'s next sign-in.', 'Anonymization masks CNIC, phone and names for zone admins and in exports. Retention controls how long unlinked detections are kept.'] },
  { module: 'users', title: 'Managing users', body: ['Create accounts for zone admins and officers, assign their zone and a mobile number for the OTP. Deactivated users cannot sign in.'] },
  { module: 'help', title: 'Signing in and your session', body: ['Sign in with your email and password, then enter the 6-digit code sent to your phone. Five wrong passwords lock the account for 30 seconds.', 'Sessions last 60 minutes. You get a warning five minutes before sign-out.'] },
];

const Help = () => {
  const user = useAuthStore((s) => s.user);
  const [q, setQ] = useState('');
  const items = useMemo(() => GUIDE.filter((g) => user.permissions?.[g.module] && (!q || `${g.title} ${g.body.join(' ')}`.toLowerCase().includes(q.toLowerCase().trim()))), [user, q]);
  return (
    <div>
      <PageTop title="Help & Guide" sub="Short how-tos for the modules you can use." />
      <Card>
        <Input allowClear size="large" prefix={<SearchOutlined />} placeholder="Search the guide (e.g. escalate, evidence, OTP)" value={q} onChange={(e) => setQ(e.target.value)} style={{ maxWidth: 460, marginBottom: 18 }} />
        {items.length === 0 ? <Empty description="Nothing matches your search" /> : (
          <Collapse accordion defaultActiveKey={items[0]?.module} items={items.map((g) => ({ key: g.module, label: <span style={{ color: 'var(--text)', fontWeight: 500 }}>{g.title}</span>, children: <div className="help-body"><ul>{g.body.map((b) => <li key={b}>{b}</li>)}</ul></div> }))} />
        )}
      </Card>
    </div>
  );
};

export default Help;
