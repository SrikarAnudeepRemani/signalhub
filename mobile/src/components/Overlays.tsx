// The app's own questions and short messages. Opened from anywhere with confirmAction() and notify().
import { useSyncExternalStore } from 'react';
import { Modal, Pressable, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useLayout } from '@/lib/layout';
import { dismissToast, overlayStore } from '@/lib/ui';
import { radius, useTheme } from '@/theme';

import { Icon } from './Icon';
import { Button, IconButton, Txt } from './ui';

export function Overlays() {
  const { c } = useTheme();
  const { phone } = useLayout();
  const insets = useSafeAreaInsets();
  const { dialog, toasts } = useSyncExternalStore(overlayStore.subscribe, overlayStore.get, overlayStore.get);
  return (
    <>
      <Modal visible={!!dialog} transparent animationType="fade" statusBarTranslucent onRequestClose={() => dialog?.answer(false)}>
        {dialog ? (
          <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 20 }}>
            <Pressable accessibilityLabel="Cancel" onPress={() => dialog.answer(false)} style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, backgroundColor: c.overlay }} />
            <View accessibilityViewIsModal style={{ width: '100%', maxWidth: 420, backgroundColor: c.surface, borderRadius: 16, padding: 22, boxShadow: c.shadowRaised }}>
              <Txt v="heading" style={{ fontSize: 17, lineHeight: 24 }}>{dialog.title}</Txt>
              <Txt tone="muted" style={{ marginTop: 8 }}>{dialog.message}</Txt>
              <View style={{ flexDirection: 'row', justifyContent: 'flex-end', gap: 10, marginTop: 22 }}>
                <Button title="Cancel" variant="secondary" onPress={() => dialog.answer(false)} />
                <Button title={dialog.ok} variant={dialog.destructive ? 'danger' : 'primary'} onPress={() => dialog.answer(true)} />
              </View>
            </View>
          </View>
        ) : null}
      </Modal>

      <View
        pointerEvents="box-none"
        style={{ position: 'absolute', zIndex: 20, left: phone ? 12 : undefined, right: phone ? 12 : 24, bottom: (phone ? 76 : 24) + insets.bottom, width: phone ? undefined : 360, gap: 10 }}
      >
        {toasts.map((t) => (
          <View
            key={t.id}
            accessibilityRole="alert"
            style={{ flexDirection: 'row', alignItems: 'flex-start', gap: 10, backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: c.border, padding: 14, boxShadow: c.shadowRaised }}
          >
            <View style={{ paddingTop: 1 }}>
              <Icon
                name={t.tone === 'good' ? 'circle-check' : t.tone === 'bad' ? 'circle-alert' : 'info'}
                color={t.tone === 'good' ? c.good : t.tone === 'bad' ? c.bad : c.accent}
              />
            </View>
            <View style={{ flex: 1 }}>
              <Txt v="strong">{t.title}</Txt>
              {t.message ? <Txt v="small" tone="muted" style={{ marginTop: 2 }}>{t.message}</Txt> : null}
            </View>
            <IconButton icon="x" label="Close message" size={24} onPress={() => dismissToast(t.id)} />
          </View>
        ))}
      </View>
    </>
  );
}
