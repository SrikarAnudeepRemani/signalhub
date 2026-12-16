import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { SIGNAL_BY_ID } from '@/lib/signals';
import { formatLatency, timeAgo } from '@/lib/time';
import type { Item } from '@/lib/types';
import { openUrl } from '@/lib/ui';
import { categoryColor, colors } from '@/theme';

const KIND_LABEL: Record<string, string> = {
  message: 'Message',
  email: 'Email',
  event: 'Event',
  voice_note: 'Voice note',
  call: 'Call',
};

export function ItemCard({ item }: { item: Item }) {
  const [open, setOpen] = useState(false);
  const meta = SIGNAL_BY_ID[item.signal];
  const latency = formatLatency(item.latencyMs);
  const actor = item.actor?.name || item.actor?.address;
  return (
    <Pressable onPress={() => setOpen((v) => !v)} style={({ pressed }) => [s.card, pressed && { opacity: 0.85 }]}>
      <View style={[s.stripe, { backgroundColor: categoryColor[item.category] ?? colors.accent }]} />
      <View style={{ flex: 1 }}>
        <View style={s.top}>
          <View style={[s.badge, { backgroundColor: meta?.color ?? colors.cardAlt }]}>
            <Text style={s.glyph}>{meta?.glyph ?? '•'}</Text>
          </View>
          <Text style={s.title} numberOfLines={open ? undefined : 1}>
            {item.title}
          </Text>
          <Text style={s.time}>{timeAgo(item.occurredAt)}</Text>
        </View>
        {actor ? <Text style={s.actor}>{actor}</Text> : null}
        {item.body ? (
          <Text style={s.body} numberOfLines={open ? undefined : 3}>
            {item.body}
          </Text>
        ) : null}
        <View style={s.meta}>
          {item.backfill || !latency ? (
            <Text style={[s.tag, s.tagMuted]}>history</Text>
          ) : (
            <Text style={[s.tag, s.tagLive]}>⚡ captured in {latency}</Text>
          )}
          <Text style={s.metaText}>
            {meta?.name ?? item.signal} · {KIND_LABEL[item.kind] ?? item.kind}
          </Text>
          {item.sourceUrl ? (
            <Text style={s.link} onPress={() => openUrl(item.sourceUrl)}>
              Open ↗
            </Text>
          ) : null}
        </View>
      </View>
    </Pressable>
  );
}

const s = StyleSheet.create({
  card: { flexDirection: 'row', backgroundColor: colors.card, borderRadius: 14, borderWidth: 1, borderColor: colors.border, marginBottom: 10, overflow: 'hidden', paddingRight: 12, paddingVertical: 12 },
  stripe: { width: 4, borderRadius: 2, marginRight: 12, marginLeft: 0 },
  top: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  badge: { width: 24, height: 24, borderRadius: 7, alignItems: 'center', justifyContent: 'center' },
  glyph: { color: '#fff', fontSize: 11, fontWeight: '800' },
  title: { flex: 1, color: colors.text, fontSize: 15, fontWeight: '700' },
  time: { color: colors.faint, fontSize: 12 },
  actor: { color: colors.accent, fontSize: 13, marginTop: 4, fontWeight: '600' },
  body: { color: colors.muted, fontSize: 14, marginTop: 4, lineHeight: 20 },
  meta: { flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: 8, marginTop: 8 },
  tag: { fontSize: 11, fontWeight: '700', paddingHorizontal: 7, paddingVertical: 2, borderRadius: 6, overflow: 'hidden' },
  tagLive: { color: '#86EFAC', backgroundColor: '#0F2A1A' },
  tagMuted: { color: colors.faint, backgroundColor: colors.cardAlt },
  metaText: { color: colors.faint, fontSize: 12 },
  link: { color: colors.accent, fontSize: 12, fontWeight: '700' },
});
