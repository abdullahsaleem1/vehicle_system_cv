import { useEffect, useState } from 'react';
import { Tabs, Steps, Button, Select, Modal, Input, Upload, Space, Descriptions, Timeline, Empty } from 'antd';
import { message } from '../../utils/toast';
import { ArrowLeftOutlined, InboxOutlined, FilePdfOutlined, LinkOutlined, UserSwitchOutlined, PlayCircleOutlined, SendOutlined, CheckCircleOutlined, RollbackOutlined, RedoOutlined } from '@ant-design/icons';
import { useNavigate, useParams } from 'react-router-dom';
import { Card, Pill, EmptyState } from '../../components/ui/Card';
import { CaseStatusTag, PriorityTag, VehicleChip } from '../../components/ui/Tags';
import useDataStore from '../../store/dataStore';
import { useScoped, useLookups, useUserName, useAction } from '../../hooks/useData';
import { caseService } from '../../services/dataService';
import { ROLE_BASE, ALLOWED_EVIDENCE, REPORT_KINDS } from '../../data/constants';
import { can, worksIn } from '../../utils/access';
import { fmtDate, fmtDateTime, timeAgo } from '../../utils/format';
import { downloadCasePdf } from '../../utils/export';

const STEP_OF = { Open: 0, 'Re-opened': 0, 'In Progress': 1, 'Under Review': 2, Closed: 3 };
const MAX_MB = 20;

const CaseDetail = () => {
  const { caseId } = useParams();
  const nav = useNavigate();
  const { cases, user } = useScoped();
  const store = useDataStore(); // read-only here: all changes go through caseService
  const [run, busy] = useAction();
  const { zoneName } = useLookups();
  const nameOf = useUserName();
  const [prompt, setPrompt] = useState(null); // { kind: 'close'|'reject'|'reopen', text }
  const [text, setText] = useState('');
  const [toCitizen, setToCitizen] = useState('');
  const [assignTo, setAssignTo] = useState(null);
  const [noteText, setNoteText] = useState('');
  const [linking, setLinking] = useState(null); // 'detection' | 'report'
  const [linkVal, setLinkVal] = useState(null);
  const base = ROLE_BASE[user.role];
  // API mode: the case list holds summaries only; fetch the full case (links, notes, evidence, timeline) on open
  const c = cases.find((x) => x.id === caseId);
  const listed = !!c; // after a reload the case list may arrive after this page opens
  useEffect(() => { if (listed) caseService.refresh(caseId).catch(() => null); }, [caseId, listed]);

  if (!c) {
    return (
      <Card><EmptyState title="Case not found" sub="It may not exist, or it is outside the cases you are allowed to see." />
        <div style={{ textAlign: 'center' }}><Button onClick={() => nav(`${base}/cases`)}>Back to cases</Button></div></Card>
    );
  }

  // the server lets a zone admin (for their own zone, which is all they can see) or the super admin close, return and
  // re-open cases
  const isManager = can(user, 'cases.manage');
  const isOfficer = !isManager; // works only on cases assigned to them
  const mine = isOfficer && c.assignedTo === user.id;
  const closed = c.status === 'Closed';
  const officers = store.users.filter((u) => u.role === 'officer' && u.active && worksIn(u, c.zoneId));
  const alerts = store.alerts.filter((a) => c.linkedAlertIds.includes(a.id));
  const reports = store.reports.filter((r) => c.linkedReportIds.includes(r.id));
  const zoneDetections = store.detections.filter((d) => d.zoneId === c.zoneId && d.plate).slice(0, 60);
  const freeReports = store.reports.filter((r) => r.zoneId === c.zoneId && !c.linkedReportIds.includes(r.id));
  const canEdit = !closed && (mine || !isOfficer) && c.status !== 'Under Review';

  const submitPrompt = async () => {
    if (!text.trim()) { message.warning('Please enter a note first'); return; }
    const call = { close: caseService.close, reject: caseService.returnForRework, reopen: caseService.reopen }[prompt];
    const r = await run(() => call(c.id, text.trim(), toCitizen.trim()), { key: 'prompt', success: prompt === 'close' ? 'Case closed' : prompt === 'reject' ? 'Returned for rework' : 'Case re-opened' });
    if (r.ok) { setPrompt(null); setText(''); setToCitizen(''); }
  };

  const beforeUpload = (file) => {
    if (!ALLOWED_EVIDENCE[file.type]) { message.error(`${file.name}: unsupported type. Allowed: JPEG, PNG, MP4, MP3, PDF.`); return Upload.LIST_IGNORE; }
    if (file.size > MAX_MB * 1048576) { message.error(`${file.name} is larger than ${MAX_MB} MB.`); return Upload.LIST_IGNORE; }
    // demo: small images are kept inline as a preview; backend mode uploads the file itself (multipart)
    const finish = (dataUrl) => run(() => caseService.addEvidence(c.id, { refType: 'file', type: file.type, name: file.name, size: file.size, note: '', dataUrl }, file), { success: `${file.name} attached`, key: 'upload' });
    if (file.type.startsWith('image/') && file.size < 300000) { const r = new FileReader(); r.onload = () => finish(r.result); r.readAsDataURL(file); } else finish(undefined);
    return false;
  };

  const startAction = () => run(() => caseService.start(c.id), { success: 'Investigation started', key: 'start' });
  const submitReview = () => {
    if (!c.notes.length && !c.evidence.length) { message.warning('Add at least one note or piece of evidence before submitting for review.'); return; }
    run(() => caseService.submitForReview(c.id), { success: 'Submitted for senior review', key: 'submit' });
  };

  const actionBar = (
    <Space wrap>
      {!isOfficer && !closed && (
        <>
          <Select style={{ width: 200 }} placeholder="Assign to officer" value={assignTo} onChange={setAssignTo} options={officers.map((o) => ({ value: o.id, label: o.name }))} suffixIcon={<UserSwitchOutlined />} notFoundContent="No officers in this zone" />
          <Button disabled={!assignTo} loading={busy === 'assign'} onClick={async () => { const r = await run(() => caseService.assign(c.id, assignTo), { success: `Assigned to ${nameOf(assignTo)}`, key: 'assign' }); if (r.ok) setAssignTo(null); }}>Assign</Button>
        </>
      )}
      {mine && ['Open', 'Re-opened'].includes(c.status) && <Button type="primary" icon={<PlayCircleOutlined />} loading={busy === 'start'} onClick={startAction}>Start investigation</Button>}
      {mine && c.status === 'In Progress' && <Button type="primary" icon={<SendOutlined />} loading={busy === 'submit'} onClick={submitReview}>Submit for review</Button>}
      {isManager && c.status === 'Under Review' && (
        <>
          <Button type="primary" icon={<CheckCircleOutlined />} onClick={() => { setPrompt('close'); setText(''); }}>Approve & close</Button>
          <Button icon={<RollbackOutlined />} onClick={() => { setPrompt('reject'); setText(''); }}>Return for rework</Button>
        </>
      )}
      {isManager && closed && !c.archivedAt && <Button icon={<RedoOutlined />} onClick={() => { setPrompt('reopen'); setText(''); }}>Re-open</Button>}
      {c.archivedAt && <Button icon={<InboxOutlined />} loading={busy === 'archive'} onClick={() => run(() => caseService.downloadArchive(c.id), { key: 'archive' })}>Archive file</Button>}
      <Button icon={<FilePdfOutlined />} onClick={() => downloadCasePdf(c, { zoneName, nameOf, fmt: fmtDateTime })}>Summary PDF</Button>
    </Space>
  );

  const evidenceTab = (
    <div>
      {canEdit && (
        <>
          <Upload.Dragger multiple showUploadList={false} beforeUpload={beforeUpload} accept=".jpg,.jpeg,.png,.mp4,.mp3,.pdf" style={{ marginBottom: 14 }}>
            <p style={{ fontSize: 28, color: 'var(--accent)' }}><InboxOutlined /></p>
            <p style={{ color: 'var(--text)' }}>Click or drag evidence here</p>
            <p className="card-sub">JPEG, PNG, MP4, MP3 or PDF · up to {MAX_MB} MB each</p>
          </Upload.Dragger>
          <Space style={{ marginBottom: 16 }} wrap>
            <Button icon={<LinkOutlined />} onClick={() => { setLinking('detection'); setLinkVal(null); }}>Link detection event</Button>
            <Button icon={<LinkOutlined />} onClick={() => { setLinking('report'); setLinkVal(null); }}>Link citizen report</Button>
          </Space>
        </>
      )}
      {c.evidence.length === 0 ? <Empty description="No evidence attached yet" /> : (
        <div>{c.evidence.map((e) => (
          <div key={e.id} style={{ padding: '12px 0', borderBottom: '1px solid var(--border)' }}>
            <div style={{ display: 'flex', gap: 14, width: '100%' }}>
              {e.dataUrl ? <img src={e.dataUrl} alt={e.name} style={{ width: 72, height: 54, objectFit: 'cover', borderRadius: 6, border: '1px solid var(--border)' }} />
                : <div style={{ width: 72, height: 54, borderRadius: 6, background: 'var(--primary-bg)', display: 'grid', placeItems: 'center', color: 'var(--accent)', fontWeight: 700, fontSize: 12 }}>{e.refType === 'file' ? (ALLOWED_EVIDENCE[e.type] || 'FILE') : e.refType.toUpperCase()}</div>}
              <div style={{ flex: 1, minWidth: 0 }}>
                <div style={{ color: 'var(--text)', fontSize: 13.5 }}>{e.name || `${e.refType} ${e.refId}`} <span className="card-sub">· {e.sha256 ? <span title={`SHA-256 ${e.sha256}`}>SHA-256 {e.sha256.slice(0, 12)}…</span> : e.id}</span></div>
                <div className="card-sub" style={{ fontSize: 11.5 }}>{e.size ? `${(e.size / 1024).toFixed(0)} KB · ` : ''}{e.refType === 'file' ? 'added' : 'linked'}{e.addedBy ? ` by ${nameOf(e.addedBy)}` : ''} · {timeAgo(e.addedAt)}</div>
                {canEdit ? (
                  <Input size="small" style={{ marginTop: 6 }} placeholder="Add an annotation..." defaultValue={e.note} onBlur={(ev) => ev.target.value !== (e.note || '') && run(() => caseService.annotateEvidence(c.id, e.id, ev.target.value), { success: 'Annotation saved' })} />
                ) : e.note && <div style={{ marginTop: 4, fontSize: 12.5, color: 'var(--text-2)' }}>{e.note}</div>}
              </div>
            </div>
          </div>
        ))}</div>
      )}
    </div>
  );

  const items = [
    { key: 'overview', label: 'Overview', children: (
      <div style={{ display: 'grid', gap: 18 }}>
        <Descriptions column={{ xs: 1, md: 2 }} size="small" bordered styles={{ label: { width: 150 } }}>
          <Descriptions.Item label="Type">{c.type}</Descriptions.Item>
          <Descriptions.Item label="Zone">{zoneName(c.zoneId)}</Descriptions.Item>
          <Descriptions.Item label="Created">{fmtDateTime(c.createdAt)} by {nameOf(c.createdBy)}</Descriptions.Item>
          <Descriptions.Item label="Assigned officer">{c.assignedTo ? nameOf(c.assignedTo) : <span style={{ color: 'var(--warning)' }}>Unassigned</span>}</Descriptions.Item>
          <Descriptions.Item label="Description" span={2}>{c.description || '-'}</Descriptions.Item>
          {c.resolution ? <Descriptions.Item label="Resolution" span={2}>{c.resolution}</Descriptions.Item> : null}
        </Descriptions>
        <div>
          <div className="card-title" style={{ fontSize: 14, marginBottom: 10 }}>Linked alerts</div>
          {alerts.length === 0 ? <span className="card-sub">None</span> : alerts.map((a) => (
            <div key={a.id} className="pill-row" style={{ gridTemplateColumns: '1fr 1.2fr 1.4fr 80px', padding: '10px 18px' }}>
              <span className="plate-text">{a.plate}</span><VehicleChip color={a.color} type={a.vehicleType} name={a.vehicleName} /><span>{a.reason}</span><span className="card-sub">{a.id}</span>
            </div>
          ))}
        </div>
        <div>
          <div className="card-title" style={{ fontSize: 14, marginBottom: 10 }}>Linked citizen reports</div>
          {reports.length === 0 ? <span className="card-sub">None</span> : reports.map((r) => (
            <div key={r.id} className="pill-row" style={{ gridTemplateColumns: '90px 1fr 1.6fr', padding: '10px 18px' }}>
              <span className="card-sub">{r.id}</span><span>{REPORT_KINDS[r.kind]}</span><span style={{ color: 'var(--text-2)' }}>{r.description}</span>
            </div>
          ))}
        </div>
      </div>
    ) },
    { key: 'evidence', label: `Evidence (${c.evidence.length})`, children: evidenceTab },
    { key: 'notes', label: `Notes (${c.notes.length})`, children: (
      <div>
        {canEdit && (
          <div style={{ display: 'flex', gap: 10, marginBottom: 16 }}>
            <Input.TextArea rows={2} value={noteText} onChange={(e) => setNoteText(e.target.value)} placeholder="Add an investigation note..." />
            <Button type="primary" loading={busy === 'note'} onClick={async () => { if (!noteText.trim()) return; const r = await run(() => caseService.addNote(c.id, noteText.trim()), { key: 'note', success: 'Note added' }); if (r.ok) setNoteText(''); }}>Add note</Button>
          </div>
        )}
        {c.notes.length === 0 ? <Empty description="No notes yet" /> : [...c.notes].reverse().map((n) => (
          <div key={n.id} className="pill-row" style={{ display: 'block', padding: '12px 16px' }}>
            <div style={{ color: 'var(--text)', fontSize: 13 }}>{n.text}</div>
            <div className="card-sub" style={{ fontSize: 11.5, marginTop: 4 }}>{nameOf(n.by)} · {fmtDateTime(n.at)}</div>
          </div>
        ))}
      </div>
    ) },
    { key: 'timeline', label: 'Timeline', children: (
      <Timeline style={{ marginTop: 8 }} items={[...c.timeline].reverse().map((t) => ({ content: <div style={{ fontSize: 13 }}><b style={{ color: 'var(--text)' }}>{t.action}</b>{t.detail ? <span style={{ color: 'var(--text-2)' }}> · {t.detail}</span> : null}<div className="card-sub" style={{ fontSize: 11.5 }}>{nameOf(t.by)} · {fmtDateTime(t.at)}</div></div> }))} />
    ) },
  ];

  return (
    <div>
      <Button type="link" icon={<ArrowLeftOutlined />} onClick={() => nav(`${base}/cases`)} style={{ marginBottom: 8, paddingInline: 0 }}>All cases</Button>
      <Card style={{ marginBottom: 16 }} padding={24}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 16, flexWrap: 'wrap', marginBottom: 18 }}>
          <div>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
              <span className="mono" style={{ color: 'var(--muted)', fontSize: 13 }}>{c.id}</span><CaseStatusTag status={c.status} /><PriorityTag priority={c.priority} />
              {c.archivedAt && <Pill tone="neutral">Archived {fmtDate(c.archivedAt)}</Pill>}
              {isOfficer && !mine && <Pill tone="neutral">Read only</Pill>}
            </div>
            <h2 style={{ fontSize: 22, marginTop: 8 }}>{c.title}</h2>
            <div className="card-sub" style={{ marginTop: 2 }}>{c.type} · {zoneName(c.zoneId)} · opened {fmtDateTime(c.createdAt)}</div>
          </div>
          {actionBar}
        </div>
        <Steps size="small" current={closed ? 4 : STEP_OF[c.status]} status={c.status === 'Re-opened' ? 'error' : 'process'} items={[{ title: 'Open' }, { title: 'In Progress' }, { title: 'Under Review' }, { title: 'Closed' }]} />
        {c.status === 'Under Review' && isOfficer && <div className="card-sub" style={{ marginTop: 14 }}>This case is with your zone administrator for review. You will be notified if it is returned.</div>}
      </Card>
      <Card><Tabs items={items} /></Card>

      <Modal open={!!prompt} onCancel={() => setPrompt(null)} onOk={submitPrompt} confirmLoading={busy === 'prompt'} okText={prompt === 'close' ? 'Close case' : prompt === 'reject' ? 'Return case' : 'Re-open case'}
        title={prompt === 'close' ? 'Approve and close case' : prompt === 'reject' ? 'Return case for rework' : 'Re-open case'} destroyOnHidden>
        <p className="card-sub" style={{ marginBottom: 10 }}>{prompt === 'close' ? 'Add the resolution notes. The case and its linked alerts will be closed.' : prompt === 'reject' ? 'Tell the officer what still needs to be done.' : 'Re-opening needs a reason and is recorded in the audit log.'}</p>
        <Input.TextArea rows={4} value={text} onChange={(e) => setText(e.target.value)} placeholder={prompt === 'close' ? 'Resolution notes (staff only)' : 'Reason'} />
        {prompt === 'close' && <Input.TextArea rows={3} maxLength={1000} style={{ marginTop: 12 }} value={toCitizen} onChange={(e) => setToCitizen(e.target.value)} aria-label="Message to the citizen" placeholder="Message to citizens whose reports are linked (optional)" />}
      </Modal>

      <Modal open={!!linking} onCancel={() => setLinking(null)} title={linking === 'detection' ? 'Link a detection event' : 'Link a citizen report'} okText="Link" okButtonProps={{ disabled: !linkVal }} confirmLoading={busy === 'link'} destroyOnHidden
        onOk={() => {
          let ev;
          if (linking === 'detection') { const d = zoneDetections.find((x) => x.id === linkVal); ev = { refType: 'detection', refId: d.id, name: `${d.plate} at ${d.cameraId}`, note: `${d.color} ${d.type}, ${Math.round(d.confidence * 100)}% confidence` }; }
          else { const rp = freeReports.find((x) => x.id === linkVal); ev = { refType: 'report', refId: rp.id, name: `${REPORT_KINDS[rp.kind]} ${rp.id}`, note: rp.description }; }
          run(() => caseService.addEvidence(c.id, ev), { success: 'Linked to case', key: 'link' }).then((r) => r.ok && setLinking(null));
        }}>
        <Select style={{ width: '100%', marginTop: 8 }} showSearch optionFilterProp="label" placeholder={`Select a ${linking}`} value={linkVal} onChange={setLinkVal}
          options={linking === 'detection' ? zoneDetections.map((d) => ({ value: d.id, label: `${d.plate} · ${d.cameraId} · ${d.color} ${d.type} · ${timeAgo(d.ts)}` })) : freeReports.map((r) => ({ value: r.id, label: `${r.id} · ${REPORT_KINDS[r.kind]} · ${r.description.slice(0, 50)}` }))} />
      </Modal>
    </div>
  );
};

export default CaseDetail;
