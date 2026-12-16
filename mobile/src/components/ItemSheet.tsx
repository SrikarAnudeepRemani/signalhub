import { Modal, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useLayout } from '@/lib/layout';
import type { Item } from '@/lib/types';
import { useTheme } from '@/theme';

import { ItemDetails } from './ItemDetails';
import { IconButton } from './ui';

/** One item in full: from the bottom on a phone, from the right on a larger screen. */
export function ItemSheet({ item, onClose }: { item: Item | null; onClose: () => void }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={!!item} transparent animationType={phone ? 'slide' : 'fade'} statusBarTranslucent onRequestClose={onClose}>
      <View style={{ flex: 1, flexDirection: phone ? 'column' : 'row', justifyContent: 'flex-end' }}>
        <Pressable accessibilityLabel="Close details" onPress={onClose} style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: c.overlay }} />
        <View
          accessibilityViewIsModal
          style={[
            { backgroundColor: c.surface, boxShadow: c.shadowRaised },
            phone
              ? { maxHeight: '86%', borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingBottom: insets.bottom }
              : { width: 460, paddingTop: insets.top },
          ]}
        >
          <View style={{ position: 'absolute', top: 18, right: 16, zIndex: 2 }}><IconButton icon="x" label="Close details" onPress={onClose} /></View>
          {item ? <ItemDetails item={item} /> : null}
        </View>
      </View>
    </Modal>
  );
}
