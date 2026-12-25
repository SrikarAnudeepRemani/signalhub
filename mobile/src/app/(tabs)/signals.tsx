// In simple words: The Signals page: one card for each signal, to connect or disconnect it and see its status.

import { useRouter } from 'expo-router';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { View } from 'react-native';

import { Icon } from '@/components/Icon';
import { SignalCard } from '@/components/SignalCard';
import { LivePill, Page, Txt } from '@/components/ui';
import { clearAndroidToken } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { isElsewhere, useCatalog, type SignalMeta } from '@/lib/catalog';
import { connectOAuth, disconnectSignal, syncSignal } from '@/lib/connect';
import { useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { useNow } from '@/lib/time';
import type { ConnectionStatus, SignalId } from '@/lib/types';
import { confirmAction, notify } from '@/lib/ui';
import { useTheme } from '@/theme';

export default function Signals() {
  const { user } = useAuth();
  const router = useRouter();
  const { c } = useTheme();
  const { content, phone } = useLayout();
  const { signals, categories, thisPhone } = useCatalog();
  const { connections, ready, live } = useConnections(user?.uid);
  const [busy, setBusy] = useState<SignalId | null>(null);
  const [syncing, setSyncing] = useState<SignalId | null>(null);
  useNow(); // keeps "2m ago" true

  // The sign-in finishes in another window, so success shows up here as a change of status
  const before = useRef<Record<SignalId, ConnectionStatus | undefined>>({});
  useEffect(() => {
    if (!ready) return;
    for (const s of signals) {
      const was = before.current[s.id]; // unknown on the first look, which is not news
      const now = connections[s.id]?.status ?? 'disconnected';
      if (s.connect === 'oauth' && now === 'connected' && was && was !== 'connected') {
        notify(`${s.name} is connected`, 'New items arrive in your feed within seconds.', 'good');
      }
      before.current[s.id] = now;
    }
  }, [connections, ready, signals]);

  const connected = signals.filter((s) => connections[s.id]?.status === 'connected').length;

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
      if (meta.id === thisPhone?.id) await clearAndroidToken();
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
      elsewhere={isElsewhere(meta) ? meta.setup?.elsewhere : null}
      onConnect={() => onConnect(meta)}
      onDisconnect={() => onDisconnect(meta)}
      onSync={() => onSync(meta)}
    />
  );
  const groups = categories.map((category) => ({ category, list: signals.filter((s) => s.category === category.id) })).filter((g) => g.list.length);
  const headings = groups.map(({ category }) => (
    <View key={category.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 8 }}>
      <Icon name={category.icon} size={15} color={c.faint} />
      <Txt v="small" tone="muted" style={{ fontWeight: '600' }}>{category.label}</Txt>
    </View>
  ));
  const longest = Math.max(...groups.map((g) => g.list.length));
  const gap = phone ? 12 : 16;

  return (
    <Page title="Signals" subtitle={ready ? `${connected} of ${signals.length} connected. Connect or disconnect any of them at any time.` : 'Loading…'} right={<LivePill live={live} />}>
      {content >= 250 * groups.length ? (
        // One column for each group. Cards are laid out in rows, so they line up.
        <View style={{ gap: 12 }}>
          <Grid columns={groups.length} gap={gap} cells={headings} />
          <Grid columns={groups.length} gap={gap} cells={Array.from({ length: longest }, (_, row) => groups.map((g) => g.list[row] && card(g.list[row]))).flat()} />
        </View>
      ) : (
        <View style={{ gap: 22 }}>
          {groups.map(({ category, list }, i) => (
            <View key={category.id} style={{ gap: 10 }}>
              {headings[i]}
              <Grid columns={content >= 560 ? 2 : 1} gap={gap} cells={list.map(card)} />
            </View>
          ))}
        </View>
      )}
      <View style={{ flexDirection: 'row', justifyContent: 'center', alignItems: 'center', gap: 8, marginTop: 26 }}>
        <Icon name="shield-check" size={15} color={c.faint} />
        <Txt v="small" tone="faint" style={{ flexShrink: 1 }}>SignalHub only reads, unless you allow it to create events. It never changes or deletes anything in your apps.</Txt>
      </View>
    </Page>
  );
}

/** Rows of equal columns. An empty cell keeps its place, so the cards below each other line up. */
function Grid({ columns, gap, cells }: { columns: number; gap: number; cells: ReactNode[] }) {
  const rows = Array.from({ length: Math.ceil(cells.length / columns) }, (_, row) => Array.from({ length: columns }, (_, column) => cells[row * columns + column]));
  return (
    <View style={{ gap }}>
      {rows.map((row, i) => (
        <View key={i} style={{ flexDirection: 'row', gap }}>{row.map((cell, j) => <View key={j} style={{ flex: 1, minWidth: 0 }}>{cell}</View>)}</View>
      ))}
    </View>
  );
}
