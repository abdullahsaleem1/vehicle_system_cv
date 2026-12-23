import { View, ScrollView, RefreshControl, StyleSheet } from 'react-native';
import { SafeAreaView, useSafeAreaInsets } from 'react-native-safe-area-context';
import { StatusBar } from 'expo-status-bar';
import { palette, spacing } from '../../constants/colors';

/**
 * Screen shell.
 *
 * Native-stack headers already consume the top inset, so this only handles
 * the bottom inset — getting that wrong is what produces a tab bar that
 * overlaps the last row of a list on gesture-nav devices.
 *
 * `scroll` opts into a ScrollView with optional pull-to-refresh, which every
 * data-backed screen in the app needs.
 *
 * `statusBarStyle` is opt-in: screens that sit under a coloured header need
 * light glyphs, everything else keeps the app-wide dark default.
 */
export default function Screen({
  children,
  scroll = false,
  onRefresh,
  refreshing = false,
  padded = true,
  edges = ['bottom'],
  contentContainerStyle,
  statusBarStyle,
  style,
}) {
  const insets = useSafeAreaInsets();
  const bottomPadding = edges.includes('bottom') ? Math.max(insets.bottom, spacing.md) : 0;

  const shell = (content) => (
    <SafeAreaView edges={edges} style={[styles.root, style]}>{content}</SafeAreaView>
  );

  const body = scroll ? (
    <ScrollView
      style={styles.flex}
      contentContainerStyle={[
        styles.column,
        padded && styles.padded,
        { paddingBottom: spacing.xl + bottomPadding },
        contentContainerStyle,
      ]}
      keyboardShouldPersistTaps="handled"
      keyboardDismissMode="on-drag"
      refreshControl={
        onRefresh ? (
          <RefreshControl
            refreshing={refreshing}
            onRefresh={onRefresh}
            tintColor={palette.blue600}
            colors={[palette.blue600]}
          />
        ) : undefined
      }
    >
      {children}
    </ScrollView>
  ) : (
    <View style={[styles.flex, styles.column, padded && styles.padded, contentContainerStyle]}>{children}</View>
  );

  return (
    <>
      {statusBarStyle ? <StatusBar style={statusBarStyle} /> : null}
      {shell(body)}
    </>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: palette.white },
  flex: { flex: 1 },
  padded: { padding: spacing.lg },
  // Lines of text stay readable on a computer
  column: { width: '100%', maxWidth: 860, alignSelf: 'center' },
});
