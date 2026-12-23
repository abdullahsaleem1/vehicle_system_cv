import { useState } from 'react';
import { StyleSheet, View } from 'react-native';
import { Icon, Switch } from 'react-native-paper';
import { HelperText, Text } from '../../i18n/Text';

import PrimaryButton from '../common/PrimaryButton';
import FormField from '../common/FormField';
import SelectField from '../common/SelectField';
import { useProtectVehicle } from '../../hooks/queries';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';
import { confirmAction } from '../../utils/confirm';
import { formatRelative } from '../../utils/format';

const HOURS = Array.from({ length: 24 }, (_, h) => {
  const value = `${String(h).padStart(2, '0')}:00`;
  return { value, label: value };
});

/**
 * Stolen-vehicle protection for one vehicle.
 *
 * The owner locks the parked vehicle. If a camera then sees it move, they are asked whether it is them. "It is stolen"
 * needs no form or document, because staff checked the papers when the vehicle was added.
 */
export default function ProtectionPanel({ vehicle }) {
  const protect = useProtectVehicle();
  const [reporting, setReporting] = useState(false);
  const [note, setNote] = useState('');
  const { id, plate, lock } = vehicle;
  const act = (action) => protect.mutate({ id, ...action }, { onSuccess: () => setReporting(false) });
  const failed = protect.isError ? <HelperText type="error" visible>{protect.error?.message ?? 'This did not work. Please try again.'}</HelperText> : null;

  if (vehicle.verification !== 'VERIFIED') {
    return (
      <View style={styles.panel}>
        <Text style={styles.hint}>You can lock this vehicle against theft once staff have checked its papers.</Text>
      </View>
    );
  }

  if (lock.stolen) {
    return (
      <View style={[styles.panel, styles.red]} accessibilityRole="alert">
        <Heading icon="car-emergency" color={palette.red700} text="Reported stolen" />
        <Text style={styles.text}>Every camera is looking for this vehicle. You will get a message when one sees it. Tell the police as well, and do not follow it yourself.</Text>
        <PrimaryButton label="I have it back" icon="check" mode="outlined" compact loading={protect.isPending} testID={`found-${plate}`}
          onPress={() => confirmAction({
            title: 'Do you have your vehicle back?', message: 'The cameras will stop looking for it.', action: 'I have it back',
            onConfirm: () => act({ found: true }),
          })} />
        {failed}
      </View>
    );
  }

  const report = reporting ? (
    <>
      <FormField label="When and where? (optional)" value={note} onChangeText={setNote} maxLength={1000} multiline numberOfLines={2}
        placeholder="e.g. from outside my house, after 2 AM" testID={`stolen-note-${plate}`} />
      <View style={styles.actions}>
        <PrimaryButton label="Report it stolen" icon="shield-alert" tone="danger" compact loading={protect.isPending}
          onPress={() => act({ stolen: true, note })} testID={`stolen-send-${plate}`} />
        <PrimaryButton label="Go back" mode="text" compact onPress={() => setReporting(false)} />
      </View>
    </>
  ) : null;

  if (lock.moved) {
    return (
      <View style={[styles.panel, styles.amber]} accessibilityRole="alert">
        <Heading icon="car-search" color={palette.amber700} text="Is it you driving?" />
        <Text style={styles.text}>
          {t('You locked this vehicle, but it was seen at {camera} {when}.', { camera: lock.moved.camera, when: formatRelative(lock.moved.at) })}
        </Text>
        {report ?? (
          <View style={styles.actions}>
            <PrimaryButton label="Yes, it is me" icon="check" compact loading={protect.isPending} onPress={() => act({ locked: false })} testID={`mine-${plate}`} />
            <PrimaryButton label="No, it is stolen" icon="shield-alert" tone="danger" compact disabled={protect.isPending} onPress={() => setReporting(true)} testID={`stolen-${plate}`} />
          </View>
        )}
        {failed}
      </View>
    );
  }

  const nightly = Boolean(lock.from);
  return (
    <View style={styles.panel}>
      <Row title="Parked lock" on={lock.on} disabled={protect.isPending} testID={`lock-${plate}`}
        hint={lock.on ? 'Locked. If a camera sees it move, you are asked at once.' : 'Turn it on when you park. If a camera then sees the vehicle move, you are asked at once.'}
        onChange={(on) => act({ locked: on })} />
      <Row title="Lock it every night" on={nightly} disabled={protect.isPending} testID={`night-${plate}`}
        hint="Works by itself, also when you forget."
        onChange={(on) => act({ from: on ? '23:00' : null, to: on ? '06:00' : null })} />
      {nightly ? (
        <View style={styles.actions}>
          <SelectField label="From" value={lock.from} options={HOURS} onValueChange={(from) => act({ from, to: lock.to })} containerStyle={styles.hour} />
          <SelectField label="Until" value={lock.to} options={HOURS} onValueChange={(to) => act({ from: lock.from, to })} containerStyle={styles.hour} />
        </View>
      ) : null}
      {report ?? <PrimaryButton label="My vehicle was stolen" icon="shield-alert" mode="outlined" tone="danger" compact onPress={() => setReporting(true)} testID={`stolen-${plate}`} />}
      {failed}
    </View>
  );
}

function Heading({ icon, color, text }) {
  return (
    <View style={styles.heading}>
      <Icon source={icon} size={20} color={color} />
      <Text style={[styles.headingText, { color }]}>{text}</Text>
    </View>
  );
}

function Row({ title, hint, on, onChange, disabled, testID }) {
  return (
    <View style={styles.row}>
      <View style={styles.rowText}>
        <Text style={styles.title}>{title}</Text>
        <Text style={styles.hint}>{hint}</Text>
      </View>
      <Switch value={on} onValueChange={onChange} disabled={disabled} color={palette.blue800} accessibilityLabel={t(title)} testID={testID} />
    </View>
  );
}

const styles = StyleSheet.create({
  panel: { marginHorizontal: spacing.md, marginBottom: spacing.md, padding: spacing.md, gap: spacing.sm, borderRadius: radius.md, backgroundColor: palette.slate100 },
  red: { backgroundColor: palette.red100 },
  amber: { backgroundColor: palette.amber100 },
  heading: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  headingText: { flex: 1, fontSize: 15, fontWeight: '800' },
  text: { fontSize: 13, color: palette.slate900, lineHeight: 19 },
  row: { flexDirection: 'row', alignItems: 'center', gap: spacing.md },
  rowText: { flex: 1 },
  title: { fontSize: 14, fontWeight: '700', color: palette.slate900 },
  hint: { fontSize: 12, color: palette.slate700, lineHeight: 17 },
  actions: { flexDirection: 'row', flexWrap: 'wrap', gap: spacing.sm },
  hour: { flex: 1, minWidth: 110, marginBottom: 0 },
});
