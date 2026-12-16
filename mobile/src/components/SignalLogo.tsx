import { Image, View, type ImageSourcePropType } from 'react-native';

import { SIGNAL_BY_ID } from '@/lib/signals';
import type { SignalId } from '@/lib/types';
import { useTheme } from '@/theme';

const LOGOS: Record<SignalId, ImageSourcePropType> = {
  slack: require('../../assets/logos/slack.png'),
  teams: require('../../assets/logos/teams.png'),
  outlook_mail: require('../../assets/logos/outlook_mail.png'),
  apple_mail: require('../../assets/logos/apple_mail.png'),
  siri: require('../../assets/logos/siri.png'),
  android: require('../../assets/logos/android.png'),
  google_calendar: require('../../assets/logos/google_calendar.png'),
  outlook_calendar: require('../../assets/logos/outlook_calendar.png'),
};

/** The product's logo on a white tile, so it looks right on light and dark pages. */
export function SignalLogo({ signal, size = 40, faded }: { signal: SignalId; size?: number; faded?: boolean }) {
  const { dark } = useTheme();
  const inner = Math.round(size * 0.6);
  return (
    <View
      style={{
        width: size, height: size, borderRadius: Math.round(size * 0.27), alignItems: 'center', justifyContent: 'center',
        backgroundColor: '#FFFFFF', borderWidth: 1, borderColor: dark ? '#FFFFFF' : '#E2E7EF', opacity: faded ? 0.55 : 1,
      }}
    >
      <Image source={LOGOS[signal]} style={{ width: inner, height: inner }} resizeMode="contain" accessibilityLabel={SIGNAL_BY_ID[signal]?.name} />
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
