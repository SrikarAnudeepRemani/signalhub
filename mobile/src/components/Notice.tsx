// In simple words: A simple full page with a short message, for example while something loads.

import type { ReactNode } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { useTheme } from '@/theme';

import { Txt } from './ui';

/** Short full-page message, for pages people only pass through. */
export function Notice({ art, title, text, busy }: { art?: ReactNode; title: string; text?: string; busy?: boolean }) {
  const { c } = useTheme();
  return (
    <View style={{ flex: 1, alignItems: 'center', justifyContent: 'center', padding: 28, backgroundColor: c.bg }}>
      {art}
      <Txt v="title" style={{ marginTop: art ? 20 : 0, textAlign: 'center' }}>{title}</Txt>
      {text ? <Txt tone="muted" style={{ marginTop: 8, textAlign: 'center', maxWidth: 380 }}>{text}</Txt> : null}
      {busy ? <ActivityIndicator color={c.accent} style={{ marginTop: 20 }} /> : null}
    </View>
  );
}
