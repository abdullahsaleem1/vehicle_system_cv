import { Stack } from 'expo-router';
import { palette } from '../../constants/colors';

/**
 * Anchor for this group. Without it, deep-linking straight into e.g.
 * `/lost-plate` would unmount the tab navigator and the citizen would have no
 * screen behind the modal to dismiss back to.
 */
export const unstable_settings = {
  anchor: '(tabs)',
};

/**
 * Modal stack.
 *
 * Every screen here is a focused, single-purpose task that should feel
 * separate from the tab context: the three reporting flows (FR-12/13/15),
 * add-vehicle (FR-14), detection history (FR-14), the plate scanner (FR-10),
 * the shared submission-confirmation screen, and profile.
 *
 * The reporting forms are long and contain pickers and keyboard input, so
 * they use `modal` (full-height) rather than `formSheet` — a bottom sheet
 * with detents is the wrong affordance for a multi-field submission.
 */
export default function ModalLayout() {
  return (
    <Stack
      screenOptions={{
        presentation: 'modal',
        headerStyle: { backgroundColor: palette.blue600 },
        headerTintColor: palette.white,
        headerTitleStyle: { fontWeight: '700', fontSize: 17 },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: palette.white },
        // Every modal opens with a brand-blue header, so the status bar sits
        // on blue and needs light glyphs.
        statusBarStyle: 'light',
        // Dismissal affordance on Android, where modal slides have no grabber.
        headerBackButtonDisplayMode: 'minimal',
      }}
    >
      <Stack.Screen name="profile" options={{ title: 'My Profile' }} />
      <Stack.Screen name="plate-scanner" options={{ title: 'Scan Number Plate' }} />
      <Stack.Screen name="suspicious-report" options={{ title: 'Report Vehicle' }} />
      <Stack.Screen name="lost-plate" options={{ title: 'Report Lost / Stolen Plate' }} />
      <Stack.Screen name="new-complaint" options={{ title: 'Traffic Complaint' }} />
      <Stack.Screen name="add-vehicle" options={{ title: 'Add Vehicle' }} />
      <Stack.Screen name="vehicle-detections" options={{ title: 'Detection History' }} />
      <Stack.Screen
        name="report-confirmation"
        options={{
          title: 'Submitted',
          // Success is terminal — the citizen must dismiss, not go "back".
          headerBackVisible: false,
          gestureEnabled: false,
        }}
      />
    </Stack>
  );
}
