import { useMemo, useState } from 'react';
import { Input, Collapse, Empty } from 'antd';
import { SearchOutlined } from '@ant-design/icons';
import { Card, PageTop } from '../../components/ui/Card';
import useAuthStore from '../../store/authStore';

// NFR-15: searchable in-app guide. Sections are shown only for modules the signed-in role can open.
const GUIDE = [
  { module: 'dashboard', title: 'Reading your dashboard', body: ['The summary cards at the top show live totals and update as events arrive. Click any card to jump to that module.', 'Vehicle colour and body type are classified automatically for every detection. Click a plate read to see the full record and the vehicle\'s path across cameras.'] },
  { module: 'live-monitor', title: 'Using the Live Monitor', body: ['Boxes appear on a camera tile when it reads a plate. Red boxes mean a watchlist match or suspected clone.', 'Use Pause to freeze the screen while you read an event. Recording continues in the background.', 'If the connection drops the monitor reconnects automatically every 5 seconds. Offline cameras keep detecting on their edge hardware and sync when they return.', 'Detections below the zone\'s minimum confidence are discarded and counted, never shown.'] },
  { module: 'alerts', title: 'Handling alerts', body: ['Red alerts are high severity (watchlist, stolen, clone), amber are medium (speed) and blue are low (plate anomalies).', 'Acknowledge an alert to take ownership. Alerts nobody acknowledges within 30 minutes are escalated to senior administrators automatically.', 'Plate Mismatch means the vehicle does not look like the one registered with that plate. Check the picture: if the plate was misread, correct it and the alert closes by itself.', 'Dismiss only with a reason. Link an alert to a case to track the investigation.'] },
  { module: 'patrol', title: 'Using the patrol page', body: ['Open it on a phone and share your location to see the nearest open alerts first. Your location stays in your browser.', 'Press I am on it to take an alert. Directions opens the camera\'s place in Google Maps, and Add evidence puts a photo or video in one of your open cases.'] },
  { module: 'contacts', title: 'Answering contact requests', body: ['Demo requests come from the website. Data deletion requests come from citizens in the app or portal.', 'Reply by email, then mark the request as handled with a short note.'] },
  { module: 'webhooks', title: 'Sending events to other systems', body: ['Add the other system\'s address and choose the events it should receive. Copy the signing secret when it appears, because it is shown once.', 'Use the test button, then open the history to see whether the message arrived.'] },
  { module: 'cases', title: 'Working with cases', body: ['A case moves Open, In Progress, Under Review, Closed. Zone admins create and assign cases, officers investigate, the super admin reviews and closes.', 'Officers must add at least one note or piece of evidence before submitting for review.', 'Evidence accepts JPEG, PNG, MP4, MP3 and PDF up to 20 MB. You can also link detection events and citizen reports.', 'Use Summary PDF for a printable record of the case and its timeline.'] },
  { module: 'reports', title: 'Citizen reports', body: ['Reports arrive from the mobile app. Each is cross-referenced with surveillance sightings and the watchlist.', 'Lost or stolen plate claims flag the plate on the watchlist automatically. Reject unverified claims to remove the flag.'] },
  { module: 'watchlist', title: 'Managing the watchlist', body: ['Plates use the Pakistani format, for example LHR-1234 or LEA-21-1234. Duplicate active plates are rejected.', 'Set an expiry date to stop alerts automatically, and assign a responsible officer to be notified on every sighting.'] },
  { module: 'vehicle-tracking', title: 'Tracking a vehicle', body: ['Type a plate to see its registration record, watchlist status and every sighting. The path map joins the sightings in time order. The registry is demo data.', 'No plate? Choose By description and write what was seen, such as “red Mehran near Gate 2 last night”. Below the full matches are possible ones, where the camera could not read a detail or the colour is close.', 'Every search is saved in the audit log. Control room operators must also give a reason.', 'If a plate was misread, open the sighting and choose Correct it. Alerts and the gate log follow the new plate.', 'The clone check flags a plate seen with a different colour, make or type from its record, or in two zones within minutes of each other. Treat it as a lead, not proof.'] },
  { module: 'gate-log', title: 'Using the gate log', body: ['Gate cameras add entries and exits by themselves. If a plate was not read, use Add by hand.', 'A car that enters at one gate and leaves at another is one visit. Open the Visits tab to see who is inside now.', 'Exit not seen means the car was never read leaving, so it no longer counts as inside.'] },
  { module: 'passes', title: 'Making a visitor pass', body: ['A pass covers one plate for a set time. Leave Gates empty for every gate, or choose the gates it is good for.', 'Staff get an alert when a visitor uses the wrong gate or stays past the end of the pass.'] },
  { module: 'residents', title: 'Approving residents', body: ['People ask to join from the app. Check the house, then approve or turn down the request.', 'An approved resident can make visitor passes, and their verified vehicles are logged as residents\' cars.'] },
  { module: 'gates', title: 'Setting up societies and gates', body: ['Create the society, put its zones in it, then add gates to the zones.', 'Open Zones & Devices and edit each gate camera to choose its gate and whether it sees cars entering, leaving or both.', 'Night alerts are for cars that enter without a pass. Choose the same hour twice to turn them off.'] },
  { module: 'roles', title: 'Changing what a role may do', body: ['Tick or untick a permission and save. The server applies it at once, and menus update when the person reloads.', 'A few permissions affect every society, so only the super admin can have them.'] },
  { module: 'zones', title: 'Zones and cameras', body: ['Click the map to draw a zone boundary, then set its speed limit and confidence threshold.', 'A camera must pass the connection check before it can be saved. Use the Online switch to simulate an outage and watch edge caching and sync.'] },
  { module: 'audit-logs', title: 'Audit logs', body: ['Every sign-in, edit, export and configuration change is recorded and cannot be altered. Filter by date, user or action and export to CSV or PDF.', 'Super admins can verify the hash chain to prove the log has not been tampered with.'] },
  { module: 'privacy', title: 'Privacy and compliance', body: ['Anonymization masks CNIC, phone and names for zone admins and in exports. Retention controls how long unlinked detections are kept.'] },
  { module: 'users', title: 'Managing users', body: ['Create an account, choose the role, then the zones, gates or society the person works in. Nobody can create an account stronger than their own. Deactivated users cannot sign in.'] },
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
