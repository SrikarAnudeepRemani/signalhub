import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { SignalCard } from '@/components/SignalCard';
import { Muted, Screen, Section } from '@/components/ui';
import { clearAndroidToken, isAndroid } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { connectOAuth, disconnectSignal, syncSignal } from '@/lib/connect';
import { useConnections } from '@/lib/live';
import { CATEGORIES, SIGNALS, type SignalMeta } from '@/lib/signals';
import type { SignalId } from '@/lib/types';
import { confirmAction, notify } from '@/lib/ui';
import { colors } from '@/theme';

export default function Signals() {
  const { user } = useAuth();
  const router = useRouter();
  const { connections } = useConnections(user?.uid);
  const [busy, setBusy] = useState<SignalId | null>(null);

  const connectedCount = SIGNALS.filter((s) => connections[s.id]?.status === 'connected').length;
  const totalItems = SIGNALS.reduce((n, s) => n + (connections[s.id]?.itemCount ?? 0), 0);

  async function onConnect(meta: SignalMeta) {
    if (meta.connect !== 'oauth') {
      router.push(`/connect/${meta.id}`);
      return;
    }
    setBusy(meta.id);
    try {
      await connectOAuth(meta.id);
    } catch (e) {
      notify(`Could not connect ${meta.name}`, errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function onDisconnect(meta: SignalMeta) {
    const ok = await confirmAction(`Disconnect ${meta.name}?`, 'Capture stops and SignalHub revokes its access. Captured items stay in your feed.', 'Disconnect', true);
    if (!ok) return;
    setBusy(meta.id);
    try {
      await disconnectSignal(meta.id);
      if (meta.id === 'android' && isAndroid) await clearAndroidToken();
    } catch (e) {
      notify('Disconnect failed', errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function onSync(meta: SignalMeta) {
    try {
      await syncSignal(meta.id);
    } catch (e) {
      notify('Sync failed', errorMessage(e));
    }
  }

  return (
    <Screen>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.green }} />
        <Text style={{ color: colors.text, fontSize: 15, fontWeight: '700' }}>
          {connectedCount} of 8 signals connected · {totalItems} items captured
        </Text>
      </View>
      <Muted style={{ marginTop: 4 }}>Status updates live. Connect a signal and new information flows in within seconds.</Muted>
      {CATEGORIES.map((cat) => (
        <View key={cat.id}>
          <Section title={`${cat.icon}  ${cat.label}`} />
          {SIGNALS.filter((s) => s.category === cat.id).map((meta) => (
            <SignalCard
              key={meta.id}
              meta={meta}
              connection={connections[meta.id]}
              busy={busy === meta.id}
              unavailableReason={meta.id === 'android' && !isAndroid ? 'Open SignalHub on your Android phone to connect calls & voice notes.' : null}
              onConnect={() => onConnect(meta)}
              onDisconnect={() => onDisconnect(meta)}
              onSync={() => onSync(meta)}
            />
          ))}
        </View>
      ))}
    </Screen>
  );
}
