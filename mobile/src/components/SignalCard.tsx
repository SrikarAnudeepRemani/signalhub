// In simple words: The card of one signal on the Signals page: its logo, status, speed and buttons.

import { View } from 'react-native';

import type { SignalMeta } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import { captureMode, statusOf } from '@/lib/signals';
import { formatLatency, timeAgo } from '@/lib/time';
import type { Connection } from '@/lib/types';
import { radius, useTheme } from '@/theme';

import { Icon } from './Icon';
import { SignalLogo } from './SignalLogo';
import { Button, Card, IconButton, Pill, Txt } from './ui';

type Props = {
  meta: SignalMeta;
  connection?: Connection;
  busy?: boolean;
  syncing?: boolean;
  /** Set when this device cannot connect the signal, with what to do instead. */
  elsewhere?: string | null;
  onConnect: () => void;
  onDisconnect: () => void;
  onSync: () => void;
};

export function SignalCard({ meta, connection, busy, syncing, elsewhere, onConnect, onDisconnect, onSync }: Props) {
  const { c } = useTheme();
  const status = statusOf(connection);
  const connected = connection?.status === 'connected';
  const speed = formatLatency(connection?.avgLatencyMs);
  const count = connection?.itemCount ?? 0;
  const action = connection?.status === 'error' ? 'Reconnect' : connection?.status === 'pending' ? 'Finish setup' : 'Connect';
  const { phone } = useLayout();
  const about = (
    <>
      <Txt v="heading">{meta.name}</Txt>
      <Txt v="small" tone="muted" numberOfLines={2} style={{ marginTop: 1 }}>{connected && connection?.accountLabel ? connection.accountLabel : meta.description}</Txt>
    </>
  );
  return (
    <Card style={{ padding: 16, flexGrow: 1 }}>
      <View style={{ flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12 }}>
        <SignalLogo signal={meta.id} size={44} />
        {phone ? <View style={{ flex: 1 }}>{about}</View> : null}
        <Pill label={status.label} tone={status.tone} />
      </View>
      {phone ? null : <View style={{ marginTop: 12 }}>{about}</View>}

      {connected ? (
        <View style={{ marginTop: 10, gap: 6 }}>
          <Fact icon="inbox" value={count ? `${count} captured, last ${timeAgo(connection?.lastEventAt)}` : 'Waiting for the first item'} />
          <Fact icon="zap" value={captureMode(connection, speed)} />
        </View>
      ) : null}
      {connection?.lastError ? <Note tone="bad" text={connection.lastError} /> : null}
      {connected && connection?.notice ? <Note tone="info" text={connection.notice} /> : null}
      {!connected && elsewhere ? <Note tone="info" text={elsewhere} /> : null}

      <View style={{ flex: 1 }} />
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: phone ? 14 : 16 }}>
        {connected ? (
          <>
            <Button small variant="secondary" title="Disconnect" label={`Disconnect ${meta.name}`} onPress={onDisconnect} loading={busy} style={{ flex: 1 }} />
            {connection?.mode === 'device' ? null : (
              <View style={{ borderWidth: 1, borderColor: c.borderStrong, borderRadius: radius.md, opacity: syncing ? 0.5 : 1 }}>
                <IconButton size={32} icon="refresh-cw" label={`Check ${meta.name} now`} onPress={onSync} />
              </View>
            )}
          </>
        ) : elsewhere ? null : (
          <Button small title={action} label={`${action} ${meta.name}`} onPress={onConnect} loading={busy} style={{ flex: 1 }} />
        )}
      </View>
    </Card>
  );
}

function Fact({ icon, value }: { icon: 'inbox' | 'zap'; value: string }) {
  const { c } = useTheme();
  return (
    <View style={{ flexDirection: 'row', gap: 7 }}>
      <View style={{ paddingTop: 2 }}><Icon name={icon} size={14} color={c.faint} /></View>
      <Txt v="small" tone="muted" style={{ flex: 1 }}>{value}</Txt>
    </View>
  );
}

function Note({ tone, text }: { tone: 'bad' | 'info'; text: string }) {
  const { c } = useTheme();
  return (
    <View style={{ flexDirection: 'row', gap: 8, backgroundColor: tone === 'bad' ? c.badSoft : c.sunken, borderRadius: radius.md, padding: 10, marginTop: 12 }}>
      <View style={{ paddingTop: 2 }}><Icon name={tone === 'bad' ? 'circle-alert' : 'info'} size={14} color={tone === 'bad' ? c.bad : c.muted} /></View>
      <Txt v="small" tone={tone === 'bad' ? 'bad' : 'muted'} style={{ flex: 1 }}>{text}</Txt>
    </View>
  );
}
