// In simple words: Shows the logo of a signal, and our own SignalHub logo.

import { Image, View, type ImageSourcePropType } from 'react-native';

import { useCatalog } from '@/lib/catalog';
import type { SignalId } from '@/lib/types';
import { useTheme } from '@/theme';

import { Icon } from './Icon';

/** Every picture in assets/logos, named after its signal: "./slack.png" is the logo of slack. */
const files = require.context('../../assets/logos', false, /\.png$/);
const LOGOS: Record<SignalId, ImageSourcePropType | undefined> = Object.fromEntries(files.keys().map((file) => [file.slice(2, -4), files(file)]));

/** The product's logo on a white tile, so it looks right on light and dark pages. Without a logo: its group's icon. */
export function SignalLogo({ signal, size = 40, faded }: { signal: SignalId; size?: number; faded?: boolean }) {
  const { dark } = useTheme();
  const { byId, categories } = useCatalog();
  const meta = byId[signal];
  const logo = LOGOS[signal];
  const inner = Math.round(size * 0.6);
  return (
    <View
      style={{
        width: size, height: size, borderRadius: Math.round(size * 0.27), alignItems: 'center', justifyContent: 'center',
        backgroundColor: '#FFFFFF', borderWidth: 1, borderColor: dark ? '#FFFFFF' : '#E2E7EF', opacity: faded ? 0.55 : 1,
      }}
    >
      {logo ? (
        <Image source={logo} style={{ width: inner, height: inner }} resizeMode="contain" accessibilityLabel={meta?.name} />
      ) : (
        <Icon name={categories.find((k) => k.id === meta?.category)?.icon ?? 'radio'} size={inner} color="#12284C" />
      )}
    </View>
  );
}

export function Mark({ size = 32 }: { size?: number }) {
  const { dark } = useTheme();
  return (
    <Image
      source={require('../../assets/mark.png')}
      style={{ width: size, height: size, borderRadius: size * 0.235, borderWidth: dark ? 1 : 0, borderColor: '#33446A' }}
      accessibilityLabel="SignalHub"
    />
  );
}
