import { useRef, useState } from 'react';
import { Image, Pressable, StyleSheet, View } from 'react-native';
import { useIsFocused, useRouter } from 'expo-router';
import { CameraView, useCameraPermissions } from 'expo-camera';
import { ActivityIndicator, Icon } from 'react-native-paper';
import { Text } from '../../i18n/Text';

import Screen from '../../components/common/Screen';
import FormField from '../../components/common/FormField';
import PrimaryButton from '../../components/common/PrimaryButton';
import { InlineError } from '../../components/common/States';
import { saveLastPlate } from '../../services/secureStore';
import { normalizePlate, validatePlate } from '../../utils/plate';
import { palette, radius, spacing } from '../../constants/colors';
import { t } from '../../i18n';

/**
 * Plate scanner (FR-10).
 *
 * SCOPE NOTE — on-device plate recognition is NOT implemented. The camera
 * preview and capture below exist so the flow is complete and usable today, but
 * nothing is read from the frame: the citizen types the characters they can
 * see and the capture is only shown back to them as a reference while they do
 * it. Do not present this screen as "automatic scanning" in any copy.
 *
 * Why it is stubbed rather than approximated with a bar code scanner:
 * `expo-camera`'s `scanFromURLAsync` reads bar codes and QR codes, not
 * embossed/reflective licence-plate glyphs — it would silently never match. A
 * real implementation needs either an on-device OCR model (ML Kit text
 * recognition, roughly 10 MB of assets) or a server round trip per frame. The
 * former is not worth 10 MB of install size on a data-constrained audience; the
 * latter needs a scanning endpoint that does not exist yet. Until one of those
 * is chosen, manual entry is the honest implementation, and the validator
 * running on-device means a mistyped plate is caught before it costs a request.
 *
 * The manual path is never secondary here: it is the primary path, and it is
 * the only one guaranteed to work on every device this app targets.
 */
export default function PlateScannerScreen() {
  const router = useRouter();
  const cameraRef = useRef(null);
  const isFocused = useIsFocused();

  const [permission, requestPermission] = useCameraPermissions();

  const [captured, setCaptured] = useState(null);
  const [capturing, setCapturing] = useState(false);
  const [plate, setPlate] = useState('');
  const [error, setError] = useState(null);
  const [permissionError, setPermissionError] = useState(null);

  const handleCapture = async () => {
    setCapturing(true);
    setPermissionError(null);
    try {
      const picture = await cameraRef.current?.takePictureAsync({
        quality: 0.6,
        skipProcessing: true,
        shutterSound: true,
      });
      if (picture?.uri) setCaptured(picture.uri);
    } catch {
      setPermissionError('The camera could not be used. Type the plate instead.');
    } finally {
      setCapturing(false);
    }
  };

  const handleCheck = async () => {
    const message = validatePlate(plate);
    if (message) {
      setError(message);
      return;
    }

    const normalized = normalizePlate(plate);
    setError(null);
    setPlate(normalized);
    await saveLastPlate(normalized);
    router.replace({ pathname: '/(tabs)/check-vehicle', params: { plate: normalized } });
  };

  if (!permission) {
    return (
      <Screen>
        <View style={styles.permissionBox}>
          <ActivityIndicator size="large" color={palette.blue800} />
        </View>
      </Screen>
    );
  }

  if (!permission.granted && !captured) {
    return (
      <Screen scroll>
        <PermissionGate onRequest={requestPermission} />
        <ManualEntry
          plate={plate}
          onChange={(value) => {
            setPlate(value);
            if (error) setError(null);
          }}
          error={error}
          onCheck={handleCheck}
        />
      </Screen>
    );
  }

  return (
    <Screen scroll={Boolean(captured)}>
      {captured ? (
        <View style={styles.review}>
          <Image
            source={{ uri: captured }}
            style={styles.preview}
            resizeMode="cover"
            accessibilityLabel={t('The photo you just took. Read the plate from it and type it below.')}
          />
          <View style={styles.reviewBar}>
            <Text style={styles.reviewText}>
              Read the plate from this photo and type it below.
            </Text>
            <PrimaryButton
              label="Retake"
              icon="camera-retake-outline"
              mode="text"
              compact
              onPress={() => setCaptured(null)}
              testID="scanner-retake"
            />
          </View>
        </View>
      ) : (
        <View style={styles.cameraWrap}>
          {/* Rendering is paused when the screen loses focus so the camera is
              not left running behind another modal. */}
          {isFocused ? (
            <CameraView
              ref={cameraRef}
              style={StyleSheet.absoluteFill}
              facing="back"
              animateShutter={false}
            />
          ) : null}

          {/* Viewfinder. A plate is a wide, short rectangle; matching that
              aspect ratio in the guide stops the citizen framing a square. */}
          <View style={styles.overlay} pointerEvents="none">
            <View style={styles.viewfinder} />
            <Text style={styles.guide}>
              Hold the plate inside the frame, in clear light.
            </Text>
          </View>

          <Pressable
            onPress={handleCapture}
            disabled={capturing}
            style={styles.shutter}
            accessibilityRole="button"
            accessibilityLabel={t('Take a photo of the number plate')}
            testID="scanner-shutter"
          >
            {capturing ? (
              <ActivityIndicator color={palette.blue800} />
            ) : (
              <Icon source="camera" size={26} color={palette.blue800} />
            )}
          </Pressable>
        </View>
      )}

      {permissionError ? <InlineError message={permissionError} /> : null}

      <ManualEntry
        plate={plate}
        onChange={(value) => {
          setPlate(value);
          if (error) setError(null);
        }}
        error={error}
        onCheck={handleCheck}
      />

      <Text style={styles.legal}>
        The photo is kept on this device only and is never uploaded.
      </Text>
    </Screen>
  );
}

/** Shown when the citizen declines camera access — with a way out, not a wall. */
function PermissionGate({ onRequest }) {
  return (
    <View style={styles.gate}>
      <View style={styles.gateIcon}>
        <Icon source="camera-off-outline" size={26} color={palette.blue800} />
      </View>
      <Text style={styles.gateTitle}>Camera access</Text>
      <Text style={styles.gateBody}>
        Camera access lets you photograph a plate instead of typing it. You can
        still check any vehicle by typing the number below.
      </Text>
      <PrimaryButton
        label="Allow camera"
        icon="camera"
        onPress={onRequest}
        style={styles.gateButton}
        testID="scanner-allow"
      />
    </View>
  );
}

function ManualEntry({ plate, onChange, error, onCheck }) {
  return (
    <View style={styles.manual}>
      <FormField
        label="Number plate"
        value={plate}
        onChangeText={onChange}
        onSubmitEditing={onCheck}
        error={error}
        placeholder="LHR-1234"
        autoCapitalize="characters"
        autoCorrect={false}
        returnKeyType="search"
        maxLength={10}
        helperText="Letters and numbers only, for example LHR-1234 or KHI-789."
        required
        testID="scanner-plate-input"
      />
      <PrimaryButton
        label="Check this plate"
        icon="shield-search"
        onPress={onCheck}
        disabled={!plate.trim()}
        testID="scanner-check"
      />
    </View>
  );
}

const styles = StyleSheet.create({
  permissionBox: { flex: 1, alignItems: 'center', justifyContent: 'center' },

  cameraWrap: {
    height: 320,
    borderRadius: radius.lg,
    overflow: 'hidden',
    backgroundColor: palette.slate900,
    marginBottom: spacing.lg,
    justifyContent: 'flex-end',
    alignItems: 'center',
  },
  overlay: {
    ...StyleSheet.absoluteFillObject,
    alignItems: 'center',
    justifyContent: 'center',
  },
  viewfinder: {
    width: '82%',
    height: 84,
    borderWidth: 2,
    borderColor: palette.white,
    borderRadius: 10,
    backgroundColor: 'rgba(255,255,255,0.06)',
    marginBottom: spacing.md,
  },
  guide: {
    color: palette.white,
    fontSize: 13,
    textAlign: 'center',
    paddingHorizontal: spacing.lg,
    textShadowColor: 'rgba(0,0,0,0.6)',
    textShadowRadius: 4,
  },
  shutter: {
    width: 60,
    height: 60,
    borderRadius: 30,
    backgroundColor: palette.white,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.lg,
  },

  review: { marginBottom: spacing.lg },
  preview: {
    width: '100%',
    height: 260,
    borderRadius: radius.lg,
    backgroundColor: palette.slate100,
  },
  reviewBar: { marginTop: spacing.sm },
  reviewText: { fontSize: 12, color: palette.slate500, lineHeight: 17 },

  gate: {
    backgroundColor: palette.white,
    borderRadius: radius.lg,
    borderWidth: 1,
    borderColor: palette.slate200,
    padding: spacing.lg,
    marginBottom: spacing.lg,
    alignItems: 'center',
  },
  gateIcon: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: palette.blue100,
    alignItems: 'center',
    justifyContent: 'center',
    marginBottom: spacing.md,
  },
  gateTitle: { fontSize: 17, fontWeight: '800', color: palette.slate900 },
  gateBody: {
    fontSize: 13,
    color: palette.slate500,
    textAlign: 'center',
    lineHeight: 19,
    marginTop: spacing.xs,
  },
  gateButton: { alignSelf: 'stretch', marginTop: spacing.lg },

  manual: { marginTop: spacing.xs },

  legal: {
    fontSize: 11,
    color: palette.slate500,
    lineHeight: 16,
    textAlign: 'center',
    marginTop: spacing.lg,
  },
});