// In simple words: The window that opens on top of a page. Item details and other forms are shown inside it.

import type { ReactNode } from 'react';
import { Modal, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useLayout } from '@/lib/layout';
import { useTheme } from '@/theme';

import { IconButton } from './ui';

/** Something on top of the page: from the bottom on a phone, from the right on a larger screen. */
export function Sheet({ open, closeLabel, onClose, children }: { open: boolean; closeLabel: string; onClose: () => void; children: ReactNode }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  const insets = useSafeAreaInsets();
  return (
    <Modal visible={open} transparent animationType={phone ? 'slide' : 'fade'} statusBarTranslucent onRequestClose={onClose}>
      <View style={{ flex: 1, flexDirection: phone ? 'column' : 'row', justifyContent: 'flex-end' }}>
        <Pressable accessibilityLabel={closeLabel} onPress={onClose} style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: c.overlay }} />
        <View
          accessibilityViewIsModal
          style={[
            { backgroundColor: c.surface, boxShadow: c.shadowRaised },
            phone
              ? { maxHeight: '86%', borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingBottom: insets.bottom }
              : { width: 460, paddingTop: insets.top },
          ]}
        >
          <View style={{ position: 'absolute', top: 18, right: 16, zIndex: 2 }}><IconButton icon="x" label={closeLabel} onPress={onClose} /></View>
          {children}
        </View>
      </View>
    </Modal>
  );
}
