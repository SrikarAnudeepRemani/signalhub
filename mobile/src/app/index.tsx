import { Redirect } from 'expo-router';
import { ActivityIndicator, Text, View } from 'react-native';

import { useAuth } from '@/lib/auth';
import { isConfigured } from '@/lib/config';
import { colors } from '@/theme';

export default function Index() {
  const { user, loading } = useAuth();
  if (!isConfigured) {
    return (
      <View style={{ flex: 1, padding: 24, justifyContent: 'center', backgroundColor: colors.bg }}>
        <Text style={{ color: colors.text, fontSize: 20, fontWeight: '800', marginBottom: 8 }}>SignalHub is not configured</Text>
        <Text style={{ color: colors.muted, lineHeight: 20 }}>
          Copy mobile/.env.example to mobile/.env, fill in the Firebase web config and EXPO_PUBLIC_API_BASE_URL, then restart
          the dev server (npx expo start -c).
        </Text>
      </View>
    );
  }
  if (loading) {
    return (
      <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg }}>
        <ActivityIndicator color={colors.accent} />
      </View>
    );
  }
  return <Redirect href={user ? '/signals' : '/login'} />;
}
