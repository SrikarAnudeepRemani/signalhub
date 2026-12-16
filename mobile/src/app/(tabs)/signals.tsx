import { useRouter } from 'expo-router';
import { useEffect, useRef, useState } from 'react';
import { View } from 'react-native';

import { Icon } from '@/components/Icon';
import { SignalCard } from '@/components/SignalCard';
import { LivePill, Page, Txt } from '@/components/ui';
import { clearAndroidToken, isAndroid } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { connectOAuth, disconnectSignal, syncSignal } from '@/lib/connect';
import { useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { CATEGORIES, SIGNALS, type SignalMeta } from '@/lib/signals';
import { useNow } from '@/lib/time';
import type { ConnectionStatus, SignalId } from '@/lib/types';
import { confirmAction, notify } from '@/lib/ui';
import { useTheme } from '@/theme';

export default function Signals() {
  const { user } = useAuth();
  const router = useRouter();
  const { c } = useTheme();
  const { content, phone } = useLayout();
  const { connections, ready, live } = useConnections(user?.uid);
  const [busy, setBusy] = useState<SignalId | null>(null);
  const [syncing, setSyncing] = useState<SignalId | null>(null);
  useNow(); // keeps "2m ago" true

  // The sign-in finishes in another window, so success shows up here as a change of status
  const before = useRef<Partial<Record<SignalId, ConnectionStatus>> | null>(null);
  useEffect(() => {
    if (!ready) return;
    const now = Object.fromEntries(SIGNALS.map((s) => [s.id, connections[s.id]?.status ?? 'disconnected'])) as Record<SignalId, ConnectionStatus>;
    for (const s of SIGNALS) {
      if (before.current && s.connect === 'oauth' && now[s.id] === 'connected' && before.current[s.id] !== 'connected') {
        notify(`${s.name} is connected`, 'New items arrive in your feed within seconds.', 'good');
      }
    }
    before.current = now;
  }, [connections, ready]);

  const connected = SIGNALS.filter((s) => connections[s.id]?.status === 'connected').length;

  async function onConnect(meta: SignalMeta) {
    if (meta.connect !== 'oauth') {
      router.push(`/connect/${meta.id}`);
      return;
    }
    setBusy(meta.id);
    try {
      await connectOAuth(meta.id);
    } catch (e) {
      notify(`Could not connect ${meta.name}`, errorMessage(e), 'bad');
    } finally {
      setBusy(null);
    }
  }

  async function onDisconnect(meta: SignalMeta) {
    const ok = await confirmAction(`Disconnect ${meta.name}?`, 'Capture stops and SignalHub gives up its access. Items already captured stay in your feed.', 'Disconnect', true);
    if (!ok) return;
    setBusy(meta.id);
    try {
      await disconnectSignal(meta.id);
      if (meta.id === 'android' && isAndroid) await clearAndroidToken();
      notify(`${meta.name} is disconnected`, undefined, 'good');
    } catch (e) {
      notify(`Could not disconnect ${meta.name}`, errorMessage(e), 'bad');
    } finally {
      setBusy(null);
    }
  }

  async function onSync(meta: SignalMeta) {
    setSyncing(meta.id);
    try {
      await syncSignal(meta.id);
      notify(`Checking ${meta.name}`, 'Anything new appears in your feed.');
    } catch (e) {
      notify(`Could not check ${meta.name}`, errorMessage(e), 'bad');
    } finally {
      setSyncing(null);
    }
  }

  const card = (meta: SignalMeta) => (
    <SignalCard
      key={meta.id}
      meta={meta}
      connection={connections[meta.id]}
      busy={busy === meta.id}
      syncing={syncing === meta.id}
      elsewhere={meta.id === 'android' && !isAndroid ? 'Open SignalHub on your Android phone to connect it.' : null}
      onConnect={() => onConnect(meta)}
      onDisconnect={() => onDisconnect(meta)}
      onSync={() => onSync(meta)}
    />
  );
  const heading = (category: (typeof CATEGORIES)[number]) => (
    <View key={category.id} style={{ flex: 1, flexDirection: 'row', alignItems: 'center', gap: 8 }}>
      <Icon name={category.icon} size={15} color={c.faint} />
      <Txt v="small" tone="muted" style={{ fontWeight: '600' }}>{category.label}</Txt>
    </View>
  );
  const of = (category: string) => SIGNALS.filter((s) => s.category === category);
  const gap = phone ? 12 : 16;

  return (
    <Page title="Signals" subtitle={ready ? `${connected} of ${SIGNALS.length} connected. Connect or disconnect any of them at any time.` : 'Loading…'} right={<LivePill live={live} />}>
      {content >= 1000 ? (
        // One column for each group. Cards are laid out in rows, so they line up.
        <View style={{ gap }}>
          <View style={{ flexDirection: 'row', gap, marginBottom: -4 }}>{CATEGORIES.map(heading)}</View>
          {[0, 1].map((row) => (
            <View key={row} style={{ flexDirection: 'row', gap }}>{CATEGORIES.map((category) => card(of(category.id)[row]))}</View>
          ))}
        </View>
      ) : (
        <View style={{ gap: 22 }}>
          {CATEGORIES.map((category) => (
            <View key={category.id}>
              <View style={{ flexDirection: 'row', marginBottom: 10 }}>{heading(category)}</View>
              <View style={{ flexDirection: content >= 560 ? 'row' : 'column', gap }}>{of(category.id).map(card)}</View>
            </View>
          ))}
        </View>
      )}
      <View style={{ flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 8, marginTop: 26 }}>
        <Icon name="shield-check" size={15} color={c.faint} />
        <Txt v="small" tone="faint" style={{ flexShrink: 1 }}>SignalHub only reads. It never sends, changes or deletes anything in your apps.</Txt>
      </View>
    </Page>
  );
}
