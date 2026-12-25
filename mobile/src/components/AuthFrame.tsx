// In simple words: The shared look of the login and register pages.

import type { ReactNode } from 'react';
import { ScrollView, useWindowDimensions, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useCatalog } from '@/lib/catalog';
import { useTheme } from '@/theme';

import { HubArt } from './HubArt';
import { Mark, SignalLogo } from './SignalLogo';
import { Txt } from './ui';

const NAVY = '#0F1F3D';

/** Sign-in and registration: what the product does on one side, the form on the other. */
export function AuthFrame({ title, intro, children }: { title: string; intro: string; children: ReactNode }) {
  const { c } = useTheme();
  const { signals } = useCatalog();
  const { width, height } = useWindowDimensions();
  const insets = useSafeAreaInsets();
  const split = width >= 940;

  const form = (
    <View style={{ width: '100%', maxWidth: 400 }}>
      {split ? null : (
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 11, marginBottom: 30 }}>
          <Mark size={38} />
          <Txt style={{ fontSize: 19, lineHeight: 24, fontWeight: '700', letterSpacing: -0.4 }}>SignalHub</Txt>
        </View>
      )}
      <Txt v="display" accessibilityRole="header">{title}</Txt>
      <Txt tone="muted" style={{ marginTop: 6, marginBottom: 26, fontSize: 15, lineHeight: 22 }}>{intro}</Txt>
      {children}
      {split ? null : (
        <View style={{ marginTop: 34, alignItems: 'center', gap: 12 }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'center', gap: 8 }}>{signals.map((s) => <SignalLogo key={s.id} signal={s.id} size={34} />)}</View>
          <Txt v="small" tone="faint" style={{ textAlign: 'center' }}>{signals.length} apps, one live feed</Txt>
        </View>
      )}
    </View>
  );

  return (
    <View style={{ flex: 1, flexDirection: 'row', backgroundColor: c.bg }}>
      {split ? (
        <View style={{ width: '50%', maxWidth: 760, backgroundColor: NAVY, padding: 48, justifyContent: 'space-between' }}>
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12 }}>
            <View style={{ borderRadius: 10, borderWidth: 1, borderColor: 'rgba(255,255,255,0.18)' }}><Mark size={36} /></View>
            <Txt style={{ fontSize: 19, lineHeight: 24, fontWeight: '700', letterSpacing: -0.4, color: '#FFFFFF' }}>SignalHub</Txt>
          </View>
          <View style={{ alignItems: 'center', paddingVertical: 24 }}><HubArt size={Math.max(240, Math.min(400, height - 400, width * 0.36))} /></View>
          <View>
            <Txt style={{ fontSize: 30, lineHeight: 38, fontWeight: '700', letterSpacing: -0.7, color: '#FFFFFF', maxWidth: 520 }}>Every message, email, call and meeting in one place.</Txt>
            <Txt style={{ fontSize: 16, lineHeight: 25, color: '#B8C4DA', marginTop: 12, maxWidth: 500 }}>
              SignalHub captures what is new in {signals.length} apps within seconds and keeps it in one private feed, on your phone and inside Microsoft Teams.
            </Txt>
          </View>
        </View>
      ) : null}
      <ScrollView
        style={{ flex: 1 }}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={{ flexGrow: 1, alignItems: 'center', justifyContent: split || height > 760 ? 'center' : 'flex-start', padding: 24, paddingTop: 32 + insets.top, paddingBottom: 32 + insets.bottom }}
      >
        {form}
      </ScrollView>
    </View>
  );
}
