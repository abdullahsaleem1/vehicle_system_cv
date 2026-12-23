import SelectField from './SelectField';

/**
 * "When did it happen?" as a rough answer, because few people look at the clock.
 *
 * Each answer is a time and how far off it can be. The server looks at the cameras for that whole span.
 */
const ANSWERS = [
  { value: 'now', label: 'Just now', ago: 0, margin: 5 },
  { value: '30m', label: 'About 30 minutes ago', ago: 30, margin: 20 },
  { value: '1h', label: 'About an hour ago', ago: 60, margin: 30 },
  { value: '3h', label: 'About 3 hours ago', ago: 180, margin: 60 },
  { value: '6h', label: 'About 6 hours ago', ago: 360, margin: 120 },
  { value: '12h', label: 'About 12 hours ago', ago: 720, margin: 240 },
  { value: '24h', label: 'About a day ago', ago: 1440, margin: 360 },
];

/** The form fields for one answer: `occurredAt` and `timeMargin` in minutes. Empty when nothing was chosen. */
export function whenFields(value) {
  const answer = ANSWERS.find((a) => a.value === value);
  if (!answer) return {};
  return { occurredAt: new Date(Date.now() - answer.ago * 60_000).toISOString(), timeMargin: String(answer.margin) };
}

export default function WhenField(props) {
  return (
    <SelectField label="When did it happen?" options={ANSWERS} placeholder="Choose the closest time"
      helperText="Staff check what the cameras nearby saw at that time." {...props} />
  );
}
