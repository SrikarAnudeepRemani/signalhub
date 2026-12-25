// In simple words: The first page. It sends the user to the login page or into the app.

import { Redirect } from 'expo-router';
import { ActivityIndicator, View } from 'react-native';

import { Empty } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { isConfigured } from '@/lib/config';
import { useTheme } from '@/theme';

export default function Index() {
  const { user, loading } = useAuth();
  const { c } = useTheme();
  if (isConfigured && !loading) return <Redirect href={user ? '/overview' : '/login'} />;
  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: c.bg }}>
      {isConfigured ? (
        <ActivityIndicator color={c.accent} />
      ) : (
        <Empty
          icon="settings"
          title="SignalHub is not set up yet"
          text="Copy mobile/.env.example to mobile/.env, fill in the Firebase web settings and EXPO_PUBLIC_API_BASE_URL, then restart with: npx expo start -c"
        />
      )}
    </View>
  );
}
