// Microsoft Teams personal-tab entry point (contentUrl = https://<hosting>/teams).
// Same Expo screens as the mobile app; only the platform adapters differ (popup auth via Teams).
import { useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Text, View } from 'react-native';

import { initTeams } from '@/lib/platform/teams';
import { colors } from '@/theme';

export default function TeamsEntry() {
  const router = useRouter();
  const [label, setLabel] = useState('Connecting to Microsoft Teams…');

  useEffect(() => {
    initTeams().then((inTeams) => {
      setLabel(inTeams ? 'Opening SignalHub…' : 'Not inside Teams — opening SignalHub…');
      router.replace('/');
    });
  }, [router]);

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.bg }}>
      <ActivityIndicator color={colors.accent} />
      <Text style={{ color: colors.muted, marginTop: 12 }}>{label}</Text>
    </View>
  );
}
