// In simple words: One captured item as a row in a list. A new item lights up for a moment.

// One captured item in a list. New arrivals slide in and stay lit for a moment, so a capture is easy to see.
import { useEffect, useRef, useState } from 'react';
import { Animated, Easing, Platform, View } from 'react-native';

import { useCatalog } from '@/lib/catalog';
import { headline, preview } from '@/lib/items';
import { useReducedMotion } from '@/lib/motion';
import { clock, formatLatency, timeAgo, toDate } from '@/lib/time';
import type { Item } from '@/lib/types';
import { radius, useTheme } from '@/theme';

import { Icon, type IconName } from './Icon';
import { SignalLogo } from './SignalLogo';
import { Press, Txt } from './ui';

const CALL_ICON: Record<string, IconName> = { incoming: 'phone-incoming', outgoing: 'phone-outgoing', missed: 'phone-missed', rejected: 'phone-missed' };

/** Ids that arrived while the page was open. The first load is history, not news. */
export function useFresh(items: Item[], ready: boolean): Set<string> {
  const seen = useRef<Set<string> | null>(null);
  const [fresh, setFresh] = useState<Set<string>>(() => new Set());
  useEffect(() => {
    if (!ready) return;
    if (!seen.current) {
      seen.current = new Set(items.map((i) => i.id));
      return;
    }
    const added = items.filter((i) => !seen.current!.has(i.id)).map((i) => i.id);
    if (!added.length) return;
    added.forEach((id) => seen.current!.add(id));
    // Older items that slide into a limited list when something is deleted are not new
    const recent = new Set(items.filter((i) => Date.now() - (toDate(i.capturedAt)?.getTime() ?? 0) < 120_000).map((i) => i.id));
    const news = added.filter((id) => recent.has(id));
    if (news.length) setFresh((old) => new Set([...old, ...news]));
  }, [items, ready]);
  return fresh;
}

export function SpeedTag({ item }: { item: Item }) {
  const { c } = useTheme();
  const speed = item.backfill ? null : formatLatency(item.latencyMs);
  if (!speed) return null;
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: c.goodSoft, borderRadius: radius.full, paddingHorizontal: 7, paddingVertical: 2 }}>
      <Icon name="zap" size={11} color={c.good} />
      <Txt v="caption" tone="good" style={{ fontWeight: '600' }}>{speed}</Txt>
    </View>
  );
}

type Props = { item: Item; fresh?: boolean; selected?: boolean; onPress: () => void; relative?: boolean; last?: boolean };

export function ItemRow({ item, fresh, selected, onPress, relative, last }: Props) {
  const { c } = useTheme();
  const { byId } = useCatalog();
  const still = useReducedMotion();
  const enter = useRef(new Animated.Value(fresh && !still ? 0 : 1)).current;
  const glow = useRef(new Animated.Value(0)).current;

  useEffect(() => {
    if (!fresh) return;
    const native = Platform.OS !== 'web';
    glow.setValue(1);
    const animation = Animated.parallel([
      Animated.timing(enter, { toValue: 1, duration: 420, easing: Easing.out(Easing.cubic), useNativeDriver: native }),
      Animated.timing(glow, { toValue: 0, delay: 2600, duration: 1400, useNativeDriver: native }),
    ]);
    animation.start();
    return () => animation.stop();
  }, [fresh, enter, glow]);

  const at = toDate(item.occurredAt);
  const { lead, rest } = preview(item);
  return (
    <Animated.View style={{ opacity: enter, transform: [{ translateY: enter.interpolate({ inputRange: [0, 1], outputRange: [-14, 0] }) }] }}>
      <Press
        onPress={onPress}
        accessibilityLabel={`${byId[item.signal]?.name}: ${headline(item)}, ${timeAgo(item.occurredAt)}`}
        accessibilityState={{ selected: !!selected }}
        style={({ hovered, pressed }) => ({
          flexDirection: 'row', gap: 12, paddingVertical: 12, paddingHorizontal: 12, borderRadius: radius.md, overflow: 'hidden',
          backgroundColor: selected ? c.accentSoft : hovered || pressed ? c.hover : 'transparent',
        })}
      >
        <Animated.View pointerEvents="none" style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: c.goodSoft, opacity: glow }} />
        <SignalLogo signal={item.signal} size={36} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <View style={{ flexDirection: 'row', alignItems: 'baseline', gap: 10 }}>
            <Txt v="strong" numberOfLines={1} style={{ flex: 1 }}>{headline(item)}</Txt>
            <Txt v="caption" tone="faint" style={{ fontWeight: '400' }}>{relative || !at ? timeAgo(item.occurredAt) : clock(at)}</Txt>
          </View>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 2 }}>
            {item.kind === 'call' ? <Icon name={CALL_ICON[String(item.metadata?.direction)] ?? 'phone'} size={13} color={c.muted} /> : null}
            <Txt v="small" tone="muted" numberOfLines={1} style={{ flex: 1 }}>
              {lead}
              {rest ? <Txt v="small" tone="faint">{`  ${rest}`}</Txt> : null}
            </Txt>
            <SpeedTag item={item} />
          </View>
        </View>
      </Press>
      {last ? null : <View style={{ height: 1, backgroundColor: c.border, marginLeft: 60, marginRight: 12, opacity: 0.7 }} />}
    </Animated.View>
  );
}
