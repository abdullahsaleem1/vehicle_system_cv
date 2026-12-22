/* eslint-disable react-refresh/only-export-components */
import { Alert, Button } from 'antd';
import { Pill } from '../../components/ui/Card';

export const KIND = { resident: ['Resident', 'success'], visitor: ['Visitor with pass', 'primary'], unknown: ['No pass', 'warning'] };
export const VISIT_STATUS = {
  inside: ['Inside', 'primary'], left: ['Left', 'neutral'], exit_not_seen: ['Exit not seen', 'warning'],
  entry_not_seen: ['Entry not seen', 'warning'],
};
export const DIRECTION = { entry: ['Entry', 'success'], exit: ['Exit', 'neutral'] };

export const KindPill = ({ kind, problem }) => (
  <span style={{ display: 'inline-flex', gap: 6, flexWrap: 'wrap' }}>
    <Pill tone={KIND[kind][1]}>{KIND[kind][0]}</Pill>
    {problem === 'wrong_gate' && <Pill tone="danger">Pass is for another gate</Pill>}
  </span>
);

export const LoadError = ({ error, reload }) => (error
  ? <Alert type="error" showIcon style={{ marginBottom: 14 }} title={error.message} action={<Button size="small" onClick={reload}>Try again</Button>} /> : null);

export const at = (iso) => (iso ? new Date(iso).toLocaleString('en-GB', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' }) : '–');
export const stay = (from, to) => {
  if (!from) return '–';
  const min = Math.max(0, Math.round(((to ? Date.parse(to) : Date.now()) - Date.parse(from)) / 60000));
  return min < 60 ? `${min} min` : min < 2880 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${Math.floor(min / 1440)} days`;
};
export const plateRules = [
  { required: true, message: 'Enter the plate' },
  { validator: (_, v) => (!v || /^[A-Z]{1,4}[0-9]{1,6}$/.test(String(v).toUpperCase().replace(/[^A-Z0-9]/g, '')) ? Promise.resolve()
    : Promise.reject(new Error('Use letters then digits, e.g. LEA-1234'))) },
];
