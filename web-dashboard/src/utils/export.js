// CSV and PDF exports (audit logs, case summaries). jsPDF is loaded on demand so it does not slow the first screen.
const stamp = () => new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-');

export const save = (blob, name) => {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 500);
};

export const downloadCsv = (name, columns, rows) => {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const csv = [columns.map((c) => esc(c.title)).join(','), ...rows.map((r) => columns.map((c) => esc(c.value(r))).join(','))].join('\n');
  save(new Blob([`\uFEFF${csv}`], { type: 'text/csv;charset=utf-8' }), `${name}-${stamp()}.csv`);
};

export const downloadTablePdf = async ({ name, title, subtitle, columns, rows }) => {
  const { jsPDF } = await import('jspdf');
  const autoTable = (await import('jspdf-autotable')).default;
  const doc = new jsPDF({ orientation: 'landscape', unit: 'pt', format: 'a4' });
  doc.setFontSize(16); doc.text(title, 40, 42);
  doc.setFontSize(9); doc.setTextColor(110); doc.text(subtitle || '', 40, 58);
  autoTable(doc, {
    startY: 72, head: [columns.map((c) => c.title)], body: rows.map((r) => columns.map((c) => String(c.value(r) ?? ''))),
    styles: { fontSize: 7.5, cellPadding: 3 }, headStyles: { fillColor: [11, 42, 74] }, alternateRowStyles: { fillColor: [244, 247, 251] },
    didDrawPage: () => { doc.setFontSize(8); doc.setTextColor(130); doc.text(`IVVSP · generated ${new Date().toLocaleString('en-GB')}`, 40, doc.internal.pageSize.getHeight() - 18); },
  });
  doc.save(`${name}-${stamp()}.pdf`);
};

export const downloadCasePdf = async (c, { zoneName, nameOf, fmt }) => {
  const { jsPDF } = await import('jspdf');
  const autoTable = (await import('jspdf-autotable')).default;
  const doc = new jsPDF({ unit: 'pt', format: 'a4' });
  doc.setFontSize(18); doc.text(`Case Summary: ${c.id}`, 40, 50);
  doc.setFontSize(11); doc.setTextColor(90); doc.text(c.title, 40, 70);
  autoTable(doc, {
    startY: 90, theme: 'plain', styles: { fontSize: 10, cellPadding: 3 }, columnStyles: { 0: { fontStyle: 'bold', cellWidth: 110 } },
    body: [
      ['Status', c.status], ['Priority', c.priority], ['Type', c.type], ['Zone', zoneName(c.zoneId)],
      ['Created', `${fmt(c.createdAt)} by ${nameOf(c.createdBy)}`], ['Assigned officer', nameOf(c.assignedTo)],
      ['Linked alerts', c.linkedAlertIds.join(', ') || 'None'], ['Linked reports', c.linkedReportIds.join(', ') || 'None'],
      ['Description', c.description || '-'], ['Resolution', c.resolution || '-'],
    ],
  });
  autoTable(doc, { startY: doc.lastAutoTable.finalY + 14, head: [['Evidence', 'Type', 'Added', 'Note']], headStyles: { fillColor: [11, 42, 74] }, styles: { fontSize: 9 },
    body: c.evidence.length ? c.evidence.map((e) => [e.name || `${e.refType} ${e.refId}`, e.refType, fmt(e.addedAt), e.note || '']) : [['No evidence attached', '', '', '']] });
  autoTable(doc, { startY: doc.lastAutoTable.finalY + 14, head: [['Time', 'By', 'Action', 'Detail']], headStyles: { fillColor: [11, 42, 74] }, styles: { fontSize: 9 },
    body: c.timeline.map((t) => [fmt(t.at), nameOf(t.by), t.action, t.detail || '']) });
  doc.save(`${c.id}-summary.pdf`);
};

// The security report for an audit: checks first, then the figures behind them, then what only people can state.
export const downloadReadinessPdf = async (r, { place, by, zoneName }) => {
  const { jsPDF } = await import('jspdf');
  const autoTable = (await import('jspdf-autotable')).default;
  const doc = new jsPDF({ unit: 'pt', format: 'a4' });
  const day = (v) => new Date(v).toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' });
  const TONE = { ok: ['Good', [21, 128, 61]], attention: ['Attention', [180, 83, 9]], problem: ['Problem', [185, 28, 28]], none: ['No data', [100, 116, 139]] };
  const head = { fillColor: [11, 42, 74] };
  doc.setFontSize(18); doc.text(`Security report: ${place}`, 40, 50);
  doc.setFontSize(10); doc.setTextColor(90);
  doc.text(`${day(r.since)} to ${day(r.until)}. Prepared by ${by} on ${new Date().toLocaleString('en-GB')}.`, 40, 68);
  doc.text(doc.splitTextToSize(`Zones: ${r.zones.join(', ')}.`, 515), 40, 82);
  const table = (o) => autoTable(doc, { headStyles: head, styles: { fontSize: 8.5, cellPadding: 4 }, rowPageBreak: 'avoid', margin: { bottom: 40 }, ...o, startY: o.startY ?? doc.lastAutoTable.finalY + 18 });
  table({
    startY: 104, head: [['Check', 'Result', 'Finding']], columnStyles: { 0: { fontStyle: 'bold', cellWidth: 125 }, 1: { cellWidth: 58, fontStyle: 'bold' } },
    body: r.checks.map((c) => [c.title, { content: TONE[c.status][0], styles: { textColor: TONE[c.status][1] } }, c.action ? `${c.finding}\nWhat to do: ${c.action}` : c.finding]),
  });
  table({
    head: [['Camera', 'Zone', 'Now', 'Worked', 'Hours off', 'Times off']],
    body: r.cameras.map((c) => [c.name, zoneName(String(c.zone_id)), c.silent ? 'No vehicle for 24 h' : c.working ? 'Works' : 'Not working', `${c.uptime}%`, c.hours_down, c.times_down]),
  });
  if (r.gates.length) {
    table({
      head: [['Gate', 'Entry camera', 'Exit camera', 'Guard accounts', 'Entries', 'Exits', 'Days without a record']],
      body: r.gates.map((g) => [g.name, g.entry_camera ? 'Yes' : 'Missing', g.exit_camera ? 'Yes' : 'Missing', g.guards, g.entries, g.exits, g.days_without_record.join(', ') || 'None']),
    });
  }
  table({
    head: [['To be stated by the society', '']], columnStyles: { 0: { cellWidth: 250 } }, theme: 'grid', pageBreak: 'avoid',
    body: ['Trained guards on duty, day and night', 'Security company and its licence', 'Vehicle and body scanners at the entrances', 'State of the boundary wall or fence', 'Name, signature and date'].map((x) => [x, '']),
  });
  for (let n = 1; n <= doc.getNumberOfPages(); n += 1) {
    doc.setPage(n); doc.setFontSize(8); doc.setTextColor(130);
    doc.text(`IVVSP. Figures from the system's own records. Page ${n} of ${doc.getNumberOfPages()}`, 40, doc.internal.pageSize.getHeight() - 18);
  }
  doc.save(`security-report-${place.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-${stamp()}.pdf`);
};
