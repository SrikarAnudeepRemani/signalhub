import { Redirect, Tabs } from 'expo-router';
import { useEffect } from 'react';
import { Text, type ColorValue } from 'react-native';

import { isAndroid, startCallCapture } from '@/lib/android';
import { useAuth } from '@/lib/auth';
import { useConnections } from '@/lib/live';
import { colors } from '@/theme';

const glyph = (g: string) => ({ color }: { color: ColorValue }) => <Text style={{ color, fontSize: 18 }}>{g}</Text>;

export default function TabsLayout() {
  const { user, loading } = useAuth();
  const { connections } = useConnections(user?.uid);
  const androidConnected = connections.android?.status === 'connected';

  // Android: capture calls in near real time while the app is alive (ContentObserver + on resume).
  useEffect(() => {
    if (isAndroid && androidConnected) return startCallCapture();
  }, [androidConnected]);

  if (!loading && !user) return <Redirect href="/login" />;

  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: colors.bg },
        headerTintColor: colors.text,
        headerShadowVisible: false,
        tabBarStyle: { backgroundColor: colors.card, borderTopColor: colors.border },
        tabBarActiveTintColor: colors.accent,
        tabBarInactiveTintColor: colors.faint,
      }}
    >
      <Tabs.Screen name="signals" options={{ title: 'Signals', tabBarIcon: glyph('◉') }} />
      <Tabs.Screen name="feed" options={{ title: 'Feed', tabBarIcon: glyph('≋') }} />
      <Tabs.Screen name="settings" options={{ title: 'Settings', tabBarIcon: glyph('⚙') }} />
    </Tabs>
  );
}
