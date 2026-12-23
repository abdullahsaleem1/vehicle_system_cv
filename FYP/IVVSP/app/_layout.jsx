import { useEffect } from 'react';
import { View, ActivityIndicator, StyleSheet } from 'react-native';
import { Stack, useRouter } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { PaperProvider } from 'react-native-paper';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { GestureHandlerRootView } from 'react-native-gesture-handler';
import { SafeAreaProvider } from 'react-native-safe-area-context';

import { useLanguage } from '../i18n';
import { startPush } from '../services/push';
import IVVSPTheme from '../constants/theme';
import { palette } from '../constants/colors';
import { useAuthStore, AUTH_STATUS } from '../store/authStore';

// Hold the native splash until we know whether a session exists, so the
// citizen never sees a login screen flash before an authenticated session
// resolves. Must be called at module scope, before the first render.
SplashScreen.preventAutoHideAsync();

/**
 * One QueryClient for the app lifetime.
 *
 * This MUST live at module scope. Recreating it inside the component would
 * discard every cache entry on each re-render, turning the advisories and
 * detection feeds into a re-fetch loop.
 */
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      gcTime: 5 * 60_000,
      retry: (failureCount, error) => {
        // Never retry an auth or validation failure — it will not change.
        const status = error?.status ?? error?.response?.status;
        if (status === 401 || status === 403 || status === 400 || status === 404) return false;
        return failureCount < 2;
      },
      refetchOnWindowFocus: false,
    },
    mutations: {
      // Submissions must never silently double-fire on a flaky connection.
      retry: false,
    },
  },
});

/** Releases the splash screen once the session has been restored. */
function SplashGate({ children }) {
  const status = useAuthStore((state) => state.status);

  useEffect(() => {
    if (status === AUTH_STATUS.AUTHENTICATED || status === AUTH_STATUS.UNAUTHENTICATED) {
      SplashScreen.hide();
    }
  }, [status]);

  if (status === AUTH_STATUS.IDLE || status === AUTH_STATUS.HYDRATING) {
    return (
      <View style={styles.boot}>
        <ActivityIndicator size="large" color={palette.white} />
      </View>
    );
  }

  return children;
}

export default function RootLayout() {
  const status = useAuthStore((state) => state.status);
  const { language, restore } = useLanguage();
  const hydrate = useAuthStore((state) => state.hydrate);

  // Restore the persisted session exactly once, on mount.
  // The language comes first, so that no English screen shows before an Urdu one.
  useEffect(() => {
    restore().finally(hydrate);
  }, [restore, hydrate]);

  const isAuthenticated = status === AUTH_STATUS.AUTHENTICATED;

  // Phone notifications belong to the signed-in account; signing out clears the token on the server.
  const router = useRouter();
  useEffect(() => (isAuthenticated ? startPush((route) => router.push(route)) : undefined), [isAuthenticated, router]);

  return (
    <GestureHandlerRootView style={styles.root}>
      {/* The browser version reads `dir`, phones read the style */}
      <View key={language} dir={language === 'ur' ? 'rtl' : 'ltr'} style={[styles.root, { direction: language === 'ur' ? 'rtl' : 'ltr' }]}>
      <SafeAreaProvider>
        <PaperProvider theme={IVVSPTheme}>
          <QueryClientProvider client={queryClient}>
            {/* Default: dark glyphs, because most screens sit under a white
                header. Screens with a coloured header (auth band, modal stack,
                the blue tab headers) mount their own <StatusBar /> later, and
                expo-status-bar lets the last mounted component win. */}
            <StatusBar style="dark" />
            <SplashGate>
              {/*
                Stack.Protected is the declarative guard. The previous
                redirect-in-useEffect approach let the wrong screen paint for
                one frame and could race with a deep link.
              */}
              <Stack screenOptions={{ headerShown: false }}>
                <Stack.Protected guard={isAuthenticated}>
                  <Stack.Screen name="(tabs)" />
                  <Stack.Screen name="(modal)" />
                </Stack.Protected>

                <Stack.Protected guard={!isAuthenticated}>
                  <Stack.Screen name="(auth)" />
                </Stack.Protected>
              </Stack>
            </SplashGate>
          </QueryClientProvider>
        </PaperProvider>
      </SafeAreaProvider>
      </View>
    </GestureHandlerRootView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, backgroundColor: palette.slate50 },
  boot: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    backgroundColor: palette.blue600,
  },
});
