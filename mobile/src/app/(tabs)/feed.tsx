// In simple words: The Feed page: everything we captured, newest first, with search and filters. New items
// appear by themselves.

import { useEffect, useMemo, useState } from 'react';
import { ScrollView, SectionList, TextInput, View } from 'react-native';

import { Icon, type IconName } from '@/components/Icon';
import { ItemDetails } from '@/components/ItemDetails';
import { ItemRow, useFresh } from '@/components/ItemRow';
import { ItemSheet } from '@/components/ItemSheet';
import { Button, Empty, IconButton, LivePill, Page, Press, Skeleton, Txt, inputStyle } from '@/components/ui';
import { VoiceNoteButton } from '@/components/VoiceNoteButton';
import { api, errorMessage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { useCatalog } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import { useConnections, useItems } from '@/lib/live';
import { dayName, toDate, useNow } from '@/lib/time';
import type { Category, Item } from '@/lib/types';
import { radius, useTheme } from '@/theme';

const PAGE = 60;

/** Search runs on the server, so it also finds items that are not on the screen. */
function useSearch(query: string) {
  const [state, setState] = useState<{ query: string; items: Item[]; error: string | null } | null>(null);
  useEffect(() => {
    if (!query) return;
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const res = await api<{ items: Item[] }>(`/v1/items/search?limit=100&q=${encodeURIComponent(query)}`);
        if (current) setState({ query, items: res.items, error: null });
      } catch (e) {
        if (current) setState({ query, items: [], error: errorMessage(e) });
      }
    }, 300);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query]);
  if (!query) return { items: null, error: null, searching: false };
  return { items: state?.items ?? [], error: state?.query === query ? state.error : null, searching: state?.query !== query };
}

export default function Feed() {
  const { user } = useAuth();
  const { c } = useTheme();
  const { content, phone } = useLayout();
  const [category, setCategory] = useState<Category | null>(null);
  const [text, setText] = useState('');
  const [focused, setFocused] = useState(false);
  const [max, setMax] = useState(PAGE);
  const [selected, setSelected] = useState<string | null>(null);
  const { items: liveItems, ready } = useItems(user?.uid, category, max);
  const { connections, live } = useConnections(user?.uid);
  const { categories, thisPhone } = useCatalog();
  const fresh = useFresh(liveItems, ready);
  useNow();

  const query = text.trim();
  const search = useSearch(query);
  const items = useMemo(
    () => (search.items ? search.items.filter((i) => !category || i.category === category) : liveItems),
    [search.items, liveItems, category],
  );
  const sections = useMemo(() => {
    const days = new Map<string, Item[]>();
    for (const item of items) {
      const at = toDate(item.occurredAt);
      const day = at ? dayName(at) : 'Earlier';
      days.set(day, [...(days.get(day) ?? []), item]);
    }
    return [...days].map(([title, data]) => ({ title, data }));
  }, [items]);

  const split = content >= 860;
  const chosen = items.find((i) => i.id === selected) ?? null;
  const shown = chosen ?? (split ? items[0] ?? null : null); // beside the list, the newest item is open by default
  const chips: { id: Category | null; label: string; icon: IconName }[] = [{ id: null, label: 'All', icon: 'inbox' }, ...categories];
  const loading = query ? search.searching && !items.length : !ready;

  const list = (
    <SectionList
      sections={loading ? [] : sections}
      keyExtractor={(i) => i.id}
      stickySectionHeadersEnabled
      keyboardShouldPersistTaps="handled"
      initialNumToRender={20}
      contentContainerStyle={{ paddingHorizontal: split ? 8 : 4, paddingBottom: 16, flexGrow: 1 }}
      renderSectionHeader={({ section }) => (
        <View style={{ backgroundColor: c.surface, paddingHorizontal: 12, paddingTop: 12, paddingBottom: 6 }}>
          <Txt v="caption" tone="faint" style={{ fontWeight: '600' }}>{section.title}</Txt>
        </View>
      )}
      renderItem={({ item, index, section }) => (
        <ItemRow item={item} fresh={!query && fresh.has(item.id)} selected={split && shown?.id === item.id} last={index === section.data.length - 1} onPress={() => setSelected(item.id)} />
      )}
      ListEmptyComponent={
        loading ? (
          <View style={{ padding: 14, gap: 16 }}>{[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} height={44} />)}</View>
        ) : search.error ? (
          <Empty icon="circle-alert" title="Search did not work" text={search.error} />
        ) : query ? (
          <Empty icon="search" title={`Nothing found for “${query}”`} text="Search looks at the titles, text and senders of your latest items." />
        ) : (
          <Empty icon="inbox" title="Nothing captured yet" text={category ? 'Items of this kind appear here as soon as they arrive.' : 'Connect a signal, then send yourself a message to see it arrive.'} />
        )
      }
      ListFooterComponent={
        !query && liveItems.length >= max ? (
          <View style={{ alignItems: 'center', paddingTop: 14 }}><Button small variant="secondary" title="Show older items" onPress={() => setMax((n) => n + PAGE)} /></View>
        ) : undefined
      }
    />
  );

  return (
    <Page title="Feed" subtitle="Everything captured, newest first" right={<LivePill live={live} />} fixed>
      <View style={{ gap: 12, marginBottom: phone ? 12 : 16, flexDirection: content >= 860 ? 'row' : 'column', alignItems: content >= 860 ? 'center' : 'stretch' }}>
        <View style={{ flexGrow: split ? 1 : 0, maxWidth: split ? 420 : undefined, justifyContent: 'center' }}>
          <TextInput
            value={text}
            onChangeText={setText}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            placeholder="Search messages, people, events"
            placeholderTextColor={c.faint}
            accessibilityLabel="Search"
            autoCapitalize="none"
            autoCorrect={false}
            returnKeyType="search"
            style={[inputStyle(c, focused), { paddingLeft: 40, paddingRight: 40 }]}
          />
          <View pointerEvents="none" style={{ position: 'absolute', left: 13 }}><Icon name="search" size={17} color={c.faint} /></View>
          {text ? <View style={{ position: 'absolute', right: 6 }}><IconButton icon="x" size={32} label="Clear search" onPress={() => setText('')} /></View> : null}
        </View>
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0, marginHorizontal: phone ? -16 : 0 }} contentContainerStyle={{ gap: 8, paddingHorizontal: phone ? 16 : 0 }}>
          {chips.map((chip) => {
            const on = chip.id === category;
            return (
              <Press
                key={chip.label}
                accessibilityRole="radio"
                accessibilityState={{ checked: on }}
                onPress={() => setCategory(chip.id)}
                style={({ hovered }) => ({
                  flexDirection: 'row', alignItems: 'center', gap: 7, minHeight: 36, paddingHorizontal: 13, borderRadius: radius.full, borderWidth: 1,
                  borderColor: on ? c.primary : c.border, backgroundColor: on ? c.primary : hovered ? c.hover : c.surface,
                })}
              >
                <Icon name={chip.icon} size={14} color={on ? c.onPrimary : c.muted} />
                <Txt v="small" tone={on ? 'onPrimary' : 'muted'} style={{ fontWeight: '600' }}>{chip.label}</Txt>
              </Press>
            );
          })}
        </ScrollView>
      </View>

      <View style={{ flex: 1, flexDirection: 'row', gap: 16, marginBottom: phone ? 0 : 24, marginHorizontal: phone ? -16 : 0 }}>
        <View
          style={{
            flex: split ? 1 : undefined, width: split ? undefined : '100%', backgroundColor: c.surface, borderColor: c.border, overflow: 'hidden',
            borderWidth: phone ? 0 : 1, borderTopWidth: 1, borderRadius: phone ? 0 : radius.lg, opacity: query && search.searching && items.length ? 0.6 : 1,
          }}
        >
          {list}
          <VoiceNoteButton enabled={!!thisPhone && connections[thisPhone.id]?.status === 'connected'} />
        </View>
        {split ? (
          <View style={{ flex: 1, backgroundColor: c.surface, borderWidth: 1, borderColor: c.border, borderRadius: radius.lg, overflow: 'hidden' }}>
            {shown ? <ItemDetails item={shown} /> : <View style={{ flex: 1, justifyContent: 'center' }}><Empty icon="inbox" title="Nothing selected" text="Choose an item to see everything captured about it." /></View>}
          </View>
        ) : null}
      </View>
      {split ? null : <ItemSheet item={chosen} onClose={() => setSelected(null)} />}
    </Page>
  );
}
