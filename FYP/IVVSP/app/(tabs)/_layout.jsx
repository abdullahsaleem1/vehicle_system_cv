import { StyleSheet, View } from 'react-native';
import { Tabs } from 'expo-router/js-tabs';
import { MaterialCommunityIcons } from '@expo/vector-icons';
import { Text } from '../../i18n/Text';

import useWide from '../../hooks/useWide';
import { palette, spacing } from '../../constants/colors';
import { isUrdu, t } from '../../i18n';

/**
 * Bottom tab navigator (NFR-22 navigation clarity).
 *
 * Five tabs on a phone (a sixth, Visitors, on a computer), each mapping to one functional-requirement group, so a citizen
 * can locate any feature in at most one tap from the home screen:
 *
 *   index           FR-01/FR-10..15  Home dashboard + quick actions
 *   check-vehicle   FR-10            Vehicle status check
 *   advisories      FR-11            Traffic advisories for a city / zone
 *   report          FR-12/13/15      Report hub + the ONLY report-tracking list
 *   vehicles        FR-14            My vehicles + detection history
 *
 * Profile is deliberately NOT a tab — it is low frequency and would push the
 * bar to six cramped items. It opens as a modal from the header instead.
 */

/**
 * Icons are MaterialCommunityIcons to match the Paper icon set.
 *
 * Outlined variants are named explicitly rather than derived by appending
 * `-outline`: the MDI set has no `-outline` form for every glyph (e.g.
 * `garage-outline` does not exist), and a derived name renders as an empty
 * box glyph at runtime with no build-time warning.
 */
function tabIcon(filledName, outlineName) {
  return function TabIcon({ color, size, focused }) {
    return (
      <MaterialCommunityIcons
        name={focused ? filledName : outlineName}
        color={color}
        size={size}
      />
    );
  };
}

/** Brand lockup used as the Home tab header title. */
function BrandTitle() {
  return (
    <View style={styles.brandTitle}>
      <View style={styles.brandMark}>
        <MaterialCommunityIcons name="shield-check" size={16} color={palette.white} />
      </View>
      <Text style={styles.brandText}>IVVSP</Text>
    </View>
  );
}

export default function TabsLayout() {
  const wide = useWide();
  return (
    <Tabs
      screenOptions={{
        // On a computer the tabs stand at the side, like any website's menu
        tabBarPosition: wide ? 'left' : 'bottom',
        tabBarLabelPosition: wide ? 'beside-icon' : 'below-icon',
        headerStyle: { backgroundColor: palette.white },
        headerTintColor: palette.slate900,
        headerTitleStyle: { fontWeight: '700', fontSize: 17 },
        headerShadowVisible: false,
        tabBarActiveTintColor: palette.blue600,
        tabBarActiveBackgroundColor: wide ? palette.blue100 : undefined,
        tabBarInactiveTintColor: palette.slate500,
        tabBarStyle: wide ? styles.sidebar : {
          backgroundColor: palette.white,
          borderTopColor: palette.slate200,
          // Clear the Android gesture bar now that edge-to-edge is enabled.
          height: 72,
          paddingBottom: 8,
          paddingTop: 6,
        },
        tabBarLabelStyle: { fontSize: wide ? 14 : 11, fontWeight: '600', lineHeight: isUrdu() ? 22 : 18 },
        sceneStyle: { backgroundColor: palette.white },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: t('Home'),
          headerTitle: () => <BrandTitle />,
          headerTitleAlign: isUrdu() ? 'right' : 'left',
          tabBarIcon: tabIcon('home', 'home-outline'),
          tabBarAccessibilityLabel: t('Home dashboard'),
        }}
      />
      <Tabs.Screen
        name="check-vehicle"
        options={{
          title: t('Check Vehicle'),
          tabBarLabel: wide || isUrdu() ? undefined : 'Check',
          headerStyle: { backgroundColor: palette.blue600 },
          headerTintColor: palette.white,
          headerTitleStyle: { fontWeight: '700', fontSize: 17 },
          tabBarIcon: tabIcon('car', 'car-outline'),
          tabBarAccessibilityLabel: t('Check vehicle status'),
        }}
      />
      <Tabs.Screen
        name="advisories"
        options={{
          title: t('Advisories'),
          tabBarIcon: tabIcon('bullhorn', 'bullhorn-outline'),
          tabBarAccessibilityLabel: t('Traffic and safety advisories for your area'),
        }}
      />
      <Tabs.Screen
        name="report"
        options={{
          title: t('Report'),
          headerStyle: { backgroundColor: palette.blue600 },
          headerTintColor: palette.white,
          headerTitleStyle: { fontWeight: '700', fontSize: 17 },
          tabBarIcon: tabIcon('shield-alert', 'shield-alert-outline'),
          tabBarAccessibilityLabel: t('Report a vehicle or traffic issue'),
        }}
      />
      <Tabs.Screen
        name="vehicles"
        options={{
          title: t('My Vehicles'),
          tabBarIcon: tabIcon('garage', 'garage-variant'),
          tabBarAccessibilityLabel: t('My registered vehicles'),
        }}
      />
      <Tabs.Screen
        name="visitors"
        options={{
          title: t('Visitors'),
          // Six tabs do not fit on a phone: there it opens from the Home screen
          tabBarItemStyle: wide ? undefined : { display: 'none' },
          tabBarIcon: tabIcon('account-clock', 'account-clock-outline'),
          tabBarAccessibilityLabel: t('Visitor passes for your home'),
        }}
      />
    </Tabs>
  );
}

const styles = StyleSheet.create({
  sidebar: { backgroundColor: palette.white, borderEndColor: palette.slate200, minWidth: 220, paddingTop: 12 },
  brandTitle: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  brandMark: {
    width: 26,
    height: 26,
    borderRadius: 8,
    backgroundColor: palette.blue600,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandText: {
    color: palette.blue600,
    fontSize: 17,
    fontWeight: '800',
    letterSpacing: 3,
  },
});
