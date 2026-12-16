// Teams auth popups must start on our own domain; this page forwards to the provider's sign-in page.
import { useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';
import { Platform, Text, View } from 'react-native';

import { colors } from '@/theme';

const ALLOWED = ['https://slack.com/', 'https://login.microsoftonline.com/', 'https://accounts.google.com/'];

export default function AuthStart() {
  const { u } = useLocalSearchParams<{ u?: string }>();
  const allowed = !!u && ALLOWED.some((prefix) => u.startsWith(prefix));

  useEffect(() => {
    if (Platform.OS === 'web' && allowed && u) window.location.replace(u);
  }, [allowed, u]);

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg }}>
      <Text style={{ color: colors.muted }}>{allowed ? 'Redirecting to sign-in…' : 'Invalid sign-in link.'}</Text>
    </View>
  );
}
