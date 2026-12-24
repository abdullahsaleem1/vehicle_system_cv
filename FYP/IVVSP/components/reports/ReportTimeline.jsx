import { StyleSheet, View } from 'react-native';
import { Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import { palette, spacing } from '../../constants/colors';
import { formatDateTime } from '../../utils/format';

const STEPS = {
  received: ['Received', 'We have your report.'],
  under_review: ['Under review', 'Staff are looking at it.'],
  assigned: ['Assigned', 'An officer will follow it up.'],
  investigating: ['Under investigation', 'An officer has started work on it.'],
  late: ['Late', 'It was not answered in time. Senior staff have been told.'],
  reopened: ['Opened again', 'You told us that it is not solved.'],
  resolved: ['Resolved', 'Staff have finished with it.'],
  dismissed: ['Closed without action', 'Staff could not take this further.'],
};
const ORDER = ['received', 'under_review', 'assigned', 'investigating', 'resolved'];

/** What has happened to a report, and the steps that are still to come. */
export default function ReportTimeline({ steps }) {
  if (!steps?.length) return null;
  // "Late" stands beside the steps, and a report that was opened again is under review
  const reached = steps.map((s) => (s.step === 'reopened' ? 'under_review' : s.step)).filter((s) => s !== 'late');
  const last = reached[reached.length - 1];
  const next = last === 'dismissed' ? [] : ORDER.slice(ORDER.indexOf(last) + 1);
  return (
    <View style={styles.wrap} testID="report-timeline">
      {steps.map((s, i) => {
        const [title, text] = STEPS[s.step] ?? [s.step, ''];
        const closed = s.step === 'dismissed';
        const late = s.step === 'late';
        return (
          <Row key={`${s.step}-${s.at}`} icon={closed ? 'close-circle' : late ? 'clock-alert' : 'check-circle'} color={closed ? palette.slate500 : late ? palette.amber600 : palette.green600}
            line={i < steps.length - 1 || next.length > 0}>
            <Text style={styles.title}>{title}</Text>
            <Text style={styles.time}>{formatDateTime(s.at)}</Text>
            <Text style={[styles.text, s.message && styles.message]}>{s.message || text}</Text>
          </Row>
        );
      })}
      {next.map((step, i) => (
        <Row key={step} icon="circle-outline" color={palette.slate300} line={i < next.length - 1}>
          <Text style={styles.waiting}>{STEPS[step][0]}</Text>
        </Row>
      ))}
    </View>
  );
}

function Row({ icon, color, line, children }) {
  return (
    <View style={styles.row}>
      <View style={styles.rail}>
        <Icon source={icon} size={20} color={color} />
        {line ? <View style={styles.line} /> : null}
      </View>
      <View style={styles.body}>{children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { marginTop: spacing.md, paddingTop: spacing.md, borderTopWidth: 1, borderTopColor: palette.slate200 },
  row: { flexDirection: 'row', gap: spacing.md },
  rail: { alignItems: 'center', width: 20 },
  line: { flex: 1, width: 2, backgroundColor: palette.slate200, marginVertical: 2 },
  body: { flex: 1, paddingBottom: spacing.md },
  title: { fontSize: 14, fontWeight: '700', color: palette.slate900 },
  waiting: { fontSize: 14, color: palette.slate500 },
  time: { fontSize: 12, color: palette.slate500 },
  text: { fontSize: 13, color: palette.slate700, lineHeight: 19, marginTop: 2 },
  message: { backgroundColor: palette.blue50, padding: spacing.sm, borderRadius: 8, marginTop: spacing.xs },
});
