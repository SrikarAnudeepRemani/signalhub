// In simple words: The outer frame of the whole app. It loads the fonts and the theme, and every page opens
// inside it.

import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { Platform, View } from 'react-native';

import { Overlays } from '@/components/Overlays';
import { AuthProvider, useAuth } from '@/lib/auth';
import { refreshCatalog } from '@/lib/catalog';
import { ThemeProvider, useTheme } from '@/theme';

SplashScreen.preventAutoHideAsync().catch(() => {});

export default function RootLayout() {
  const [loaded, failed] = useFonts({ Inter: require('../../assets/fonts/Inter.ttf') });
  return (
    <ThemeProvider>
      <AuthProvider>{loaded || failed ? <App /> : null}</AuthProvider>
    </ThemeProvider>
  );
}

function App() {
  const { c, dark } = useTheme();
  const { loading } = useAuth();

  useEffect(() => void refreshCatalog(), []);

  // The logo stays up until we know whether to show the sign-in page or the app
  useEffect(() => {
    if (loading) return;
    if (Platform.OS === 'web') document.getElementById('boot')?.remove();
    else SplashScreen.hide();
  }, [loading]);

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <StatusBar style={dark ? 'light' : 'dark'} />
      <Stack screenOptions={{ headerShown: false, title: 'SignalHub', contentStyle: { backgroundColor: c.bg } }}>
        <Stack.Screen name="connect/[signal]" options={{ presentation: 'modal', title: 'Connect a signal' }} />
      </Stack>
      <Overlays />
    </View>
  );
}
