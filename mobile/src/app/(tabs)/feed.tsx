import { useState } from 'react';
import { FlatList, Pressable, Text, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { ItemCard } from '@/components/ItemCard';
import { VoiceNoteButton } from '@/components/VoiceNoteButton';
import { useAuth } from '@/lib/auth';
import { useConnections, useItems } from '@/lib/live';
import { CATEGORIES } from '@/lib/signals';
import type { Category } from '@/lib/types';
import { colors } from '@/theme';

export default function Feed() {
  const { user } = useAuth();
  const [category, setCategory] = useState<Category | null>(null);
  const { items, ready } = useItems(user?.uid, category);
  const { connections } = useConnections(user?.uid);
  const chips: { id: Category | null; label: string }[] = [{ id: null, label: 'All' }, ...CATEGORIES.map((c) => ({ id: c.id, label: `${c.icon} ${c.label}` }))];

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.bg }} edges={['left', 'right']}>
      <View style={{ paddingHorizontal: 16, paddingTop: 12 }}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8 }}>
          {chips.map((c) => {
            const active = c.id === category;
            return (
              <Pressable
                key={c.label}
                onPress={() => setCategory(c.id)}
                style={{ paddingHorizontal: 12, paddingVertical: 7, borderRadius: 999, borderWidth: 1, borderColor: active ? colors.accent : colors.border, backgroundColor: active ? '#1E1B4B' : colors.card }}
              >
                <Text style={{ color: active ? colors.text : colors.muted, fontSize: 13, fontWeight: '600' }}>{c.label}</Text>
              </Pressable>
            );
          })}
        </View>
        <Text style={{ color: colors.faint, fontSize: 12, marginTop: 10 }}>● Live — newest first · tap an item to expand</Text>
      </View>
      <FlatList
        data={items}
        keyExtractor={(i) => i.id}
        renderItem={({ item }) => <ItemCard item={item} />}
        contentContainerStyle={{ padding: 16, paddingBottom: 40, maxWidth: 760, width: '100%', alignSelf: 'center' }}
        ListEmptyComponent={
          <Text style={{ color: colors.muted, textAlign: 'center', marginTop: 48, lineHeight: 22 }}>
            {ready ? 'Nothing captured yet.\nConnect a signal on the Signals tab, then send yourself a message.' : 'Loading…'}
          </Text>
        }
      />
      <VoiceNoteButton enabled={connections.android?.status === 'connected'} />
    </SafeAreaView>
  );
}
