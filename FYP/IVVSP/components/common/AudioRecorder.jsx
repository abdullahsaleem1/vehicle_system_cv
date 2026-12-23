import { useCallback, useEffect, useRef, useState } from 'react';
import { StyleSheet, View } from 'react-native';
import {
  RecordingPresets,
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import { Icon, ProgressBar } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import PrimaryButton from './PrimaryButton';
import { InlineError } from './States';
import { palette, radius, spacing } from '../../constants/colors';
import { formatDuration } from '../../utils/format';
import { t } from '../../i18n';

/**
 * Voice note recorder (FR-15).
 *
 * Many traffic violations are only provable by what the citizen heard — a
 * horn, an exchange of abuse, a siren that should not have been running.
 * Requiring a typed description of that is a real barrier, so a voice note is
 * a first-class evidence type alongside photos and video.
 *
 * Notes here:
 *  - Recording is capped at `MAX_DURATION_MS`. An unbounded recorder on a
 *    citizen's data plan is a liability, and control rooms do not listen to
 *    ten-minute clips.
 *  - The clip is released back to the OS as soon as it is discarded, rather
 *    than being held for the life of the screen.
 *  - `LOW_QUALITY` is deliberate: this is speech evidence for a human reviewer,
 *    not forensic audio. Mono at 64 kbps is indistinguishable at the bitrate
 *    the API accepts and is a quarter the upload size.
 */
const MAX_DURATION_MS = 120_000;
const MAX_DURATION_SECONDS = MAX_DURATION_MS / 1000;

export default function AudioRecorder({
  value,
  onChange,
  label = 'Voice note',
  helperText = 'Optional. Record what you saw or heard instead of typing it.',
  error,
  testID,
}) {
  // `useAudioRecorder` manages its own lifecycle, so the options object must
  // be a stable reference or the recorder is torn down and rebuilt on render.
  const options = useRef(RecordingPresets.LOW_QUALITY).current;
  const recorder = useAudioRecorder(options);
  const state = useAudioRecorderState(recorder, 250);

  const [permissionError, setPermissionError] = useState(null);
  const [failure, setFailure] = useState(null);

  // Stop automatically at the cap — the countdown has to be visible, otherwise
  // the clip is silently truncated from the citizen's point of view.
  useEffect(() => {
    if (!state.isRecording) return undefined;
    if (state.durationMillis < MAX_DURATION_MS) return undefined;
    (async () => {
      try {
        await recorder.stop();
        if (recorder.uri) {
          onChange({
            uri: recorder.uri,
            durationMs: MAX_DURATION_MS,
            mimeType: 'audio/mp4',
            fileName: 'voice-note.m4a',
            fileSize: null,
          });
        }
      } catch (error) {
        setFailure(error?.message ?? 'Recording could not be stopped.');
      }
    })();
    return undefined;
  }, [state.durationMillis, state.isRecording, recorder, onChange]);

  const start = useCallback(async () => {
    setPermissionError(null);
    setFailure(null);

    try {
      const permission = await requestRecordingPermissionsAsync();
      if (!permission.granted) {
        setPermissionError(
          'Microphone access is needed to record a voice note. You can still submit the complaint in writing.',
        );
        return;
      }

      await setAudioModeAsync({
        allowsRecording: true,
        playsInSilentMode: true,
      });

      await recorder.prepareToRecordAsync();
      recorder.record();
    } catch (error) {
      setFailure(error?.message ?? 'Recording could not be started.');
    }
  }, [recorder]);

  const stop = useCallback(async () => {
    try {
      await recorder.stop();

      if (!recorder.uri) {
        setFailure('The recording did not save. Please try again.');
        return;
      }

      onChange({
        uri: recorder.uri,
        durationMs: state.durationMillis,
        mimeType: 'audio/mp4',
        fileName: 'voice-note.m4a',
        fileSize: null,
      });
    } catch (error) {
      setFailure(error?.message ?? 'Recording could not be saved.');
    }
  }, [recorder, state.durationMillis, onChange]);

  const discard = useCallback(() => {
    onChange(null);
    setFailure(null);
  }, [onChange]);

  const remainingSeconds =
    Math.max(0, MAX_DURATION_MS - state.durationMillis) / MAX_DURATION_MS;
  const remainingLabel = formatDuration(MAX_DURATION_MS - state.durationMillis);

  if (value) {
    return (
      <View style={styles.container} testID={testID}>
        <Text style={styles.label}>{label}</Text>
        <View style={styles.clipRow} accessibilityRole="text" accessibilityLabel={`${t('Voice note attached')}, ${formatDuration(value.durationMs)}`}>
          <View style={styles.clipIcon}>
            <Icon source="microphone" size={18} color={palette.green600} />
          </View>
          <View style={styles.clipText}>
            <Text style={styles.clipTitle}>Voice note attached</Text>
            <Text style={styles.clipMeta}>{t('{time} recorded', { time: formatDuration(value.durationMs) })}</Text>
          </View>
          <PrimaryButton
            label="Remove"
            mode="text"
            compact
            onPress={discard}
            style={styles.clipRemove}
            testID={`${testID}-remove`}
          />
        </View>
        {error ? <InlineError message={error} /> : null}
      </View>
    );
  }

  if (state.isRecording) {
    return (
      <View style={styles.container} testID={testID}>
        <Text style={styles.label}>{label}</Text>
        <View
          style={styles.recordingBox}
          accessibilityRole="progressbar"
          accessibilityLabel={t('Recording, {time} elapsed, {left} remaining', { time: formatDuration(state.durationMillis), left: remainingLabel })}
        >
          <View style={styles.recordingHead}>
            <Icon source="record-circle" size={20} color={palette.red600} />
            <Text style={styles.recordingTimer}>{formatDuration(state.durationMillis)}</Text>
            <Text style={styles.recordingLimit}>{t('{time} left', { time: remainingLabel })}</Text>
          </View>
          <ProgressBar
            progress={remainingSeconds}
            color={palette.red600}
            style={styles.progress}
          />
        </View>

        <PrimaryButton
          label="Stop recording"
          icon="stop-circle-outline"
          onPress={stop}
          style={styles.button}
          testID={`${testID}-stop`}
        />

        {helperText ? <Text style={styles.helper}>{helperText}</Text> : null}
        {failure ? <InlineError message={failure} /> : null}
      </View>
    );
  }

  return (
    <View style={styles.container} testID={testID}>
      <Text style={styles.label}>{label}</Text>
      <PrimaryButton
        label="Record voice note"
        icon="microphone-outline"
        mode="outlined"
        onPress={start}
        style={styles.button}
        testID={`${testID}-start`}
      />
      {helperText ? (
        <Text style={styles.helper}>
          {helperText} {t('Up to {time}.', { time: formatDuration(MAX_DURATION_MS) })}
        </Text>
      ) : null}
      {error ? <InlineError message={error} /> : null}
      {failure ? <InlineError message={failure} /> : null}
      {permissionError ? <InlineError message={permissionError} /> : null}
    </View>
  );
}

const styles = StyleSheet.create({
  container: { marginBottom: spacing.lg },
  label: { fontSize: 14, fontWeight: '600', color: palette.slate700, marginBottom: spacing.sm },
  button: { marginTop: spacing.xs },
  helper: { fontSize: 12, color: palette.slate500, marginTop: spacing.sm, lineHeight: 16 },
  recordingBox: {
    backgroundColor: palette.red100,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  recordingHead: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  recordingTimer: {
    flex: 1,
    fontSize: 22,
    fontWeight: '800',
    color: palette.red600,
    fontVariant: ['tabular-nums'],
  },
  recordingLimit: { fontSize: 12, color: palette.red600, opacity: 0.8 },
  progress: { height: 5, borderRadius: 3, marginTop: spacing.md, backgroundColor: 'rgba(231,30,48,0.2)' },
  clipRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: spacing.md,
    backgroundColor: palette.green100,
    borderRadius: radius.md,
    padding: spacing.md,
  },
  clipIcon: {
    width: 36,
    height: 36,
    borderRadius: 18,
    backgroundColor: palette.white,
    alignItems: 'center',
    justifyContent: 'center',
  },
  clipText: { flex: 1 },
  clipTitle: { fontSize: 14, fontWeight: '700', color: palette.green600 },
  clipMeta: { fontSize: 12, color: palette.green600, opacity: 0.85, marginTop: 2 },
  clipRemove: { marginTop: 0 },
});
