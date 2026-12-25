// In simple words: The page the user sees after signing in to a provider. It says if the connection worked.

// Landing page after an OAuth sign-in (signalhub://connected on native, /connected on web / Teams popup).
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect } from 'react';
import { Platform, View } from 'react-native';

import { Icon } from '@/components/Icon';
import { Notice } from '@/components/Notice';
import { SignalLogo } from '@/components/SignalLogo';
import { useCatalog } from '@/lib/catalog';
import { notifyTeamsAuth } from '@/lib/platform/teams';
import { useTheme } from '@/theme';

export default function Connected() {
  const { status, signal, teams } = useLocalSearchParams<{ status?: string; signal?: string; teams?: string }>();
  const { c } = useTheme();
  const router = useRouter();
  const ok = status === 'connected';
  const meta = useCatalog().byId[signal ?? ''];
  const popup = Platform.OS === 'web' && typeof window !== 'undefined' && !!window.opener;

  useEffect(() => {
    let cancelled = false;
    (async () => {
      if (teams === '1' && (await notifyTeamsAuth(ok))) return; // Teams closes its auth popup
      if (popup) {
        setTimeout(() => window.close(), 1400);
        return;
      }
      setTimeout(() => !cancelled && router.replace('/signals'), 1400);
    })();
    return () => {
      cancelled = true;
    };
  }, [ok, popup, router, teams]);

  const badge = (
    <View>
      {meta ? <SignalLogo signal={meta.id} size={76} /> : null}
      <View style={{ position: meta ? 'absolute' : 'relative', right: meta ? -10 : 0, bottom: meta ? -8 : 0, width: 34, height: 34, borderRadius: 17, alignItems: 'center', justifyContent: 'center', backgroundColor: ok ? c.goodDot : c.warnDot, borderWidth: 3, borderColor: c.bg }}>
        <Icon name={ok ? 'check' : 'x'} size={17} color="#FFFFFF" stroke={3} />
      </View>
    </View>
  );
  return (
    <Notice
      art={badge}
      title={ok ? `${meta?.name ?? 'Your signal'} is connected` : 'Not connected'}
      text={ok ? 'Capture has started. New items arrive in your feed within seconds.' : 'The sign-in was cancelled. You can try again from the Signals page.'}
    />
  );
}
