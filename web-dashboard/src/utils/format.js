export const timeAgo = (ts) => {
  const s = Math.floor((Date.now() - ts) / 1000);
  if (s < 5) return 'just now';
  if (s < 60) return `${s}s ago`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
};

const opts = { day: '2-digit', month: 'short', year: 'numeric' };
export const fmtDate = (ts) => new Date(ts).toLocaleDateString('en-GB', opts);
export const fmtTime = (ts) => new Date(ts).toLocaleTimeString('en-GB', { hour12: false });
export const fmtDateTime = (ts) => `${fmtDate(ts)} ${fmtTime(ts)}`;

export const maskCnic = (v) => (v ? String(v).replace(/^(\d{5})-(\d{7})-(\d)$/, '$1-*******-$3') : '—');
export const maskPhone = (v) => (v ? String(v).replace(/(\d{4})-?(\d{3})(\d{4})/, '$1-***$3') : '—');
export const maskName = (v) => (v ? `${String(v).split(' ')[0][0]}*** ${String(v).split(' ').slice(1).map((p) => `${p[0]}.`).join(' ')}`.trim() : '—');

export const clamp = (n, a, b) => Math.max(a, Math.min(b, n));
export const rand = (a, b) => a + Math.random() * (b - a);
export const randInt = (a, b) => Math.floor(rand(a, b + 1));
export const pick = (arr) => arr[Math.floor(Math.random() * arr.length)];

// Pakistani plate: letters-digits, optionally a 2-digit year block (LHR-1234, LEA-21-1234, ABC-123)
export const PLATE_RE = /^[A-Z]{2,4}-\d{2,4}(-\d{1,4})?$/;
export const normalizePlate = (p) => String(p || '').trim().toUpperCase().replace(/\s+/g, '-');
export const isValidPlate = (p) => PLATE_RE.test(normalizePlate(p));
