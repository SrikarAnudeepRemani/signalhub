// In simple words: The frame of the four main pages, with the menu. Only signed-in users can see them.

import { Redirect } from 'expo-router';
import { Tabs } from 'expo-router/js-tabs';
import { useEffect } from 'react';

import { AppNav } from '@/components/AppNav';
import { startCallCapture } from '@/lib/android';
import { useAuth } from '@/lib/auth';
import { useCatalog } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { useTheme } from '@/theme';

export default function TabsLayout() {
  const { user, loading } = useAuth();
  const { c } = useTheme();
  const { phone } = useLayout();
  const { connections } = useConnections(user?.uid);
  const { thisPhone } = useCatalog();
  const capturing = !!thisPhone && connections[thisPhone.id]?.status === 'connected';

  // Calls on this phone are captured while the app is alive, and caught up when it opens again
  useEffect(() => {
    if (capturing) return startCallCapture();
  }, [capturing]);

  if (!loading && !user) return <Redirect href="/login" />;

  return (
    <Tabs
      tabBar={(props) => <AppNav {...props} />}
      screenOptions={{ headerShown: false, tabBarPosition: phone ? 'bottom' : 'left', sceneStyle: { backgroundColor: c.bg } }}
    >
      <Tabs.Screen name="overview" options={{ title: 'Overview · SignalHub' }} />
      <Tabs.Screen name="feed" options={{ title: 'Feed · SignalHub' }} />
      <Tabs.Screen name="signals" options={{ title: 'Signals · SignalHub' }} />
      <Tabs.Screen name="settings" options={{ title: 'Settings · SignalHub' }} />
    </Tabs>
  );
}
