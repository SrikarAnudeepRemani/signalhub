import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect } from 'react';
import { Platform, View } from 'react-native';

import { Overlays } from '@/components/Overlays';
import { AuthProvider, useAuth } from '@/lib/auth';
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

  // The logo stays up until we know whether to show the sign-in page or the app
  useEffect(() => {
    if (loading) return;
    if (Platform.OS === 'web') document.getElementById('boot')?.remove();
    else SplashScreen.hide();
  }, [loading]);

  return (
    <View style={{ flex: 1, backgroundColor: c.bg }}>
      <StatusBar style={dark ? 'light' : 'dark'} />
      <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: c.bg } }}>
        <Stack.Screen name="index" />
        <Stack.Screen name="(auth)" />
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="connect/[signal]" options={{ presentation: 'modal', title: 'Connect a signal' }} />
        <Stack.Screen name="connected" options={{ title: 'SignalHub' }} />
        <Stack.Screen name="teams" options={{ title: 'SignalHub' }} />
        <Stack.Screen name="auth-start" options={{ title: 'SignalHub' }} />
      </Stack>
      <Overlays />
    </View>
  );
}
