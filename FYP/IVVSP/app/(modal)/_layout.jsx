import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { palette } from '../../constants/colors';
import { t } from '../../i18n';

// NOTE: no `unstable_settings.anchor` here. An anchor must name a route INSIDE
// this layout; `(tabs)` lives in the root layout, so declaring it here made
// Expo Router reject every push into the modal group (Report Suspicious
// Vehicle, Profile, Lost plate, ...). Modals are only opened from inside the
// tabs, so the tab navigator is always underneath them anyway.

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
    <>
    {/* Every modal has a brand-blue header, so the status bar needs light glyphs. */}
    <StatusBar style="light" />
    <Stack
      screenOptions={{
        presentation: 'modal',
        headerStyle: { backgroundColor: palette.blue600 },
        headerTintColor: palette.white,
        headerTitleStyle: { fontWeight: '700', fontSize: 17 },
        headerShadowVisible: false,
        contentStyle: { backgroundColor: palette.white },
        // Do NOT set `statusBarStyle` here. That native-stack option needs
        // UIViewControllerBasedStatusBarAppearance=YES in Info.plist, which
        // Expo Go does not set, so on iPhone it crashed every modal on open.
        // The light status bar is set with expo-status-bar below instead.
        // Dismissal affordance on Android, where modal slides have no grabber.
        headerBackButtonDisplayMode: 'minimal',
      }}
    >
      <Stack.Screen name="profile" options={{ title: t('My Profile') }} />
      <Stack.Screen name="sos" options={{ title: t('Call for Help') }} />
      <Stack.Screen name="notifications" options={{ title: t('Notifications') }} />
      <Stack.Screen name="invite-visitor" options={{ title: t('Invite a Visitor') }} />
      <Stack.Screen name="plate-scanner" options={{ title: t('Scan Number Plate') }} />
      <Stack.Screen name="suspicious-report" options={{ title: t('Report Vehicle') }} />
      <Stack.Screen name="lost-plate" options={{ title: t('Report Lost / Stolen Plate') }} />
      <Stack.Screen name="new-complaint" options={{ title: t('Traffic Complaint') }} />
      <Stack.Screen name="add-vehicle" options={{ title: t('Add Vehicle') }} />
      <Stack.Screen name="vehicle-detections" options={{ title: t('Detection History') }} />
      <Stack.Screen
        name="report-confirmation"
        options={{
          title: t('Submitted'),
          // Success is terminal — the citizen must dismiss, not go "back".
          headerBackVisible: false,
          gestureEnabled: false,
        }}
      />
    </Stack>
    </>
  );
}
