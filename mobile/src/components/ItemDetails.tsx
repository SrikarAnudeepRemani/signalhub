// In simple words: Shows one captured item in full: who it is from, when it came, how fast we captured it, and
// the text.

import { Platform, ScrollView, View } from 'react-native';

import { useCatalog } from '@/lib/catalog';
import { KIND_LABEL, bodyOf, callLength, headline, sender, textOf } from '@/lib/items';
import { clock, dayName, formatLatency, timeRange, toDate } from '@/lib/time';
import type { Item } from '@/lib/types';
import { openUrl } from '@/lib/ui';
import { useTheme } from '@/theme';

import { Icon, type IconName } from './Icon';
import { SignalLogo } from './SignalLogo';
import { Button, Txt } from './ui';

/** Everything known about one item. Used beside the list on a computer and as a sheet on a phone. */
export function ItemDetails({ item }: { item: Item }) {
  const { c } = useTheme();
  const meta = useCatalog().byId[item.signal];
  const at = toDate(item.occurredAt);
  const captured = toDate(item.capturedAt);
  const speed = item.backfill ? null : formatLatency(item.latencyMs);
  const body = bodyOf(item);
  const join = textOf(item.metadata?.joinUrl);
  const moment = (d: Date | null) => (d ? `${dayName(d)} at ${clock(d)}` : '');

  const rows: [IconName, string, string | null][] = [
    ['user', item.kind === 'event' ? 'Organizer' : 'From', sender(item)],
    ['calendar', 'When', item.kind === 'event' ? timeRange(textOf(item.metadata?.start), textOf(item.metadata?.end)) : null],
    ['map-pin', 'Where', textOf(item.metadata?.location)],
    ['timer', 'Length', callLength(item)],
    ['clock', item.kind === 'event' ? 'Changed' : item.kind === 'email' ? 'Received' : 'Sent', moment(at)],
    ['zap', 'Captured', speed ? `${speed} later` : item.backfill ? `${moment(captured)}, from before you connected` : moment(captured)],
  ];

  return (
    <ScrollView contentContainerStyle={{ padding: 22 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
        <SignalLogo signal={item.signal} size={44} />
        <View style={{ flex: 1 }}>
          <Txt v="strong">{meta?.name}</Txt>
          <Txt v="small" tone="muted">{KIND_LABEL[item.kind]}</Txt>
        </View>
      </View>
      <Txt v="title" selectable style={{ fontSize: 20, lineHeight: 27, marginTop: 18 }}>{headline(item)}</Txt>
      <View style={{ marginTop: 16, gap: 10 }}>
        {rows.map(([icon, label, value]) =>
          value ? (
            <View key={label} style={{ flexDirection: 'row', gap: 10 }}>
              <View style={{ paddingTop: 2 }}><Icon name={icon} size={16} color={c.faint} /></View>
              <Txt v="small" tone="faint" style={{ width: 76 }}>{label}</Txt>
              <Txt v="small" selectable style={{ flex: 1 }}>{value}</Txt>
            </View>
          ) : null,
        )}
      </View>
      {body ? (
        <View style={{ borderTopWidth: 1, borderColor: c.border, marginTop: 18, paddingTop: 18 }}>
          <Txt selectable style={{ fontSize: 15, lineHeight: 24 }}>{body}</Txt>
        </View>
      ) : null}
      {item.sourceUrl || join ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 22 }}>
          {join ? <Button small icon="video" title="Join meeting" onPress={() => openUrl(join)} /> : null}
          {item.sourceUrl ? <Button small variant="secondary" icon="arrow-up-right" title={`Open in ${meta?.name ?? 'source'}`} onPress={() => openUrl(item.sourceUrl)} /> : null}
        </View>
      ) : null}
      {Platform.OS === 'web' ? null : <View style={{ height: 24 }} />}
    </ScrollView>
  );
}
