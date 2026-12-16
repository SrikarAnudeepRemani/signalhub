// Landing page after an OAuth sign-in (signalhub://connected on native, /connected on web / Teams popup).
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect } from 'react';
import { Platform, Text, View } from 'react-native';

import { notifyTeamsAuth } from '@/lib/platform/teams';
import { SIGNAL_BY_ID } from '@/lib/signals';
import type { SignalId } from '@/lib/types';
import { colors } from '@/theme';

export default function Connected() {
  const { status, signal, teams } = useLocalSearchParams<{ status?: string; signal?: string; teams?: string }>();
  const router = useRouter();
  const ok = status === 'connected';
  const name = signal ? SIGNAL_BY_ID[signal as SignalId]?.name ?? signal : 'Signal';

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (teams === '1' && (await notifyTeamsAuth(ok))) return; // Teams closes its auth popup
      if (Platform.OS === 'web' && typeof window !== 'undefined' && window.opener) {
        setTimeout(() => window.close(), 1200);
        return;
      }
      setTimeout(() => !cancelled && router.replace('/signals'), 1200);
    })();
    return () => {
      cancelled = true;
    };
  }, [ok, router, teams]);

  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 24, backgroundColor: colors.bg }}>
      <Text style={{ fontSize: 48 }}>{ok ? '✅' : '⚠️'}</Text>
      <Text style={{ color: colors.text, fontSize: 20, fontWeight: '800', marginTop: 12 }}>
        {ok ? `${name} connected` : 'Connection cancelled'}
      </Text>
      <Text style={{ color: colors.muted, marginTop: 8, textAlign: 'center' }}>
        {ok ? 'Capture has started — new items will appear in your feed within seconds.' : 'You can try again from the Signals tab.'}
      </Text>
    </View>
  );
}
