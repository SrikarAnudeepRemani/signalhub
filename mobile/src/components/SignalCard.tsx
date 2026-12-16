import { StyleSheet, Text, View } from 'react-native';

import type { SignalMeta } from '@/lib/signals';
import { formatLatency, timeAgo } from '@/lib/time';
import type { Connection } from '@/lib/types';
import { colors, statusColor } from '@/theme';

import { Button, Card, Pill } from './ui';

type Props = {
  meta: SignalMeta;
  connection?: Connection;
  busy?: boolean;
  unavailableReason?: string | null;
  onConnect: () => void;
  onDisconnect: () => void;
  onSync?: () => void;
};

const STATUS_LABEL: Record<string, string> = {
  connected: 'Connected',
  pending: 'Connecting…',
  error: 'Needs attention',
  disconnected: 'Not connected',
};

export function SignalCard({ meta, connection, busy, unavailableReason, onConnect, onDisconnect, onSync }: Props) {
  const status = connection?.status ?? 'disconnected';
  const connected = status === 'connected';
  const latency = formatLatency(connection?.avgLatencyMs);
  return (
    <Card>
      <View style={s.row}>
        <View style={[s.badge, { backgroundColor: meta.color }]}>
          <Text style={s.glyph}>{meta.glyph}</Text>
        </View>
        <View style={{ flex: 1 }}>
          <Text style={s.name}>{meta.name}</Text>
          <Text style={s.sub} numberOfLines={1}>
            {connected && connection?.accountLabel ? connection.accountLabel : meta.blurb}
          </Text>
        </View>
        <Pill label={STATUS_LABEL[status] ?? status} color={statusColor[status] ?? colors.faint} />
      </View>

      {connected ? (
        <Text style={s.stats}>
          {connection?.itemCount ?? 0} items · last {timeAgo(connection?.lastEventAt)}
          {latency ? ` · ⚡ ${latency} avg` : ''} · {connection?.mode === 'poll' ? 'polling 60s' : connection?.mode ?? ''}
        </Text>
      ) : null}
      {connection?.notice ? <Text style={s.notice}>ℹ️ {connection.notice}</Text> : null}
      {connection?.lastError ? <Text style={s.error}>⚠️ {connection.lastError}</Text> : null}
      {!connected && unavailableReason ? <Text style={s.notice}>{unavailableReason}</Text> : null}

      <View style={s.actions}>
        {connected ? (
          <>
            {onSync && connection?.mode !== 'device' ? <Button small variant="secondary" title="Sync now" onPress={onSync} /> : null}
            <Button small variant="danger" title="Disconnect" onPress={onDisconnect} loading={busy} />
          </>
        ) : (
          <Button
            small
            title={status === 'error' ? 'Reconnect' : 'Connect'}
            onPress={onConnect}
            loading={busy}
            disabled={!!unavailableReason}
          />
        )}
      </View>
    </Card>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  badge: { width: 40, height: 40, borderRadius: 12, alignItems: 'center', justifyContent: 'center' },
  glyph: { color: '#fff', fontWeight: '800', fontSize: 16 },
  name: { color: colors.text, fontSize: 16, fontWeight: '700' },
  sub: { color: colors.muted, fontSize: 13, marginTop: 2 },
  stats: { color: colors.muted, fontSize: 12, marginTop: 10 },
  notice: { color: colors.muted, fontSize: 12, marginTop: 8 },
  error: { color: '#FCA5A5', fontSize: 12, marginTop: 8 },
  actions: { flexDirection: 'row', justifyContent: 'flex-end', gap: 8, marginTop: 12 },
});
