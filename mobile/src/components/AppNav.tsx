// In simple words: The menu. It is at the side on a computer and at the bottom on a phone.

// The app's menu: names at the side on a computer, icons on a tablet or in Teams, a bottom bar on a phone.
import type { BottomTabBarProps } from 'expo-router/js-tabs';
import { View } from 'react-native';

import { signOutUser, useAuth } from '@/lib/auth';
import { RAIL, SIDEBAR, useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { statusOf } from '@/lib/signals';
import { confirmAction } from '@/lib/ui';
import { radius, useTheme } from '@/theme';

import { Icon, type IconName } from './Icon';
import { Mark } from './SignalLogo';
import { IconButton, Press, Segmented, Txt } from './ui';

const ITEMS: Record<string, { label: string; icon: IconName }> = {
  overview: { label: 'Overview', icon: 'layout-dashboard' },
  feed: { label: 'Feed', icon: 'inbox' },
  signals: { label: 'Signals', icon: 'radio' },
  settings: { label: 'Settings', icon: 'settings' },
};

const initials = (name: string) => name.split(/[\s.@_-]+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join('') || '?';

export async function askSignOut() {
  if (await confirmAction('Sign out?', 'Capture keeps running. Sign in again at any time to see it.', 'Sign out')) await signOutUser();
}

export function AppNav({ state, emitter, navigateToTab, insets }: BottomTabBarProps) {
  const { c, appearance, setAppearance, followsTeams } = useTheme();
  const { phone, wide } = useLayout();
  const { user } = useAuth();
  const { connections } = useConnections(user?.uid);
  const problems = Object.values(connections).filter((x) => statusOf(x).tone === 'bad').length;
  const name = user?.displayName || user?.email || 'Account';

  const items = state.routes.flatMap((route, index) => {
    const item = ITEMS[route.name];
    if (!item) return [];
    const active = state.index === index;
    const badge = route.name === 'signals' ? problems : 0;
    const onPress = () => {
      const event = emitter.emit({ type: 'tabPress', target: route.key, canPreventDefault: true });
      if (!active && !event.defaultPrevented) navigateToTab(route.key);
    };
    const tint = active ? (phone ? c.accent : c.text) : c.muted;
    return [
      <Press
        key={route.key}
        accessibilityRole="tab"
        accessibilityState={{ selected: active }}
        accessibilityLabel={badge ? `${item.label}, ${badge} ${badge === 1 ? 'needs' : 'need'} attention` : item.label}
        onPress={onPress}
        style={({ hovered }) =>
          phone
            ? { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 3, minHeight: 56 }
            : {
                flexDirection: wide ? 'row' : 'column', alignItems: 'center', gap: wide ? 11 : 4, borderRadius: radius.md,
                paddingHorizontal: wide ? 12 : 4, paddingVertical: wide ? 10 : 9, backgroundColor: active ? c.sunken : hovered ? c.hover : 'transparent',
              }
        }
      >
        <View>
          <Icon name={item.icon} size={wide ? 18 : 20} color={tint} stroke={active ? 2.3 : 2} />
          {badge ? <View style={{ position: 'absolute', top: -2, right: -4, width: 9, height: 9, borderRadius: 5, backgroundColor: c.badDot, borderWidth: 1.5, borderColor: c.surface }} /> : null}
        </View>
        <Txt v={wide ? 'strong' : 'caption'} numberOfLines={1} style={{ color: tint, fontWeight: active ? '600' : '500', fontSize: wide ? 14 : 11 }}>{item.label}</Txt>
      </Press>,
    ];
  });

  if (phone) {
    return (
      <View accessibilityRole="tablist" style={{ flexDirection: 'row', backgroundColor: c.surface, borderTopWidth: 1, borderColor: c.border, paddingBottom: insets.bottom }}>
        {items}
      </View>
    );
  }

  return (
    <View
      style={{
        width: (wide ? SIDEBAR : RAIL) + insets.left, paddingLeft: insets.left, paddingTop: insets.top, paddingBottom: insets.bottom,
        backgroundColor: c.surface, borderRightWidth: 1, borderColor: c.border,
      }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: wide ? 'flex-start' : 'center', gap: 11, paddingHorizontal: wide ? 20 : 0, paddingTop: 22, paddingBottom: 22 }}>
        <Mark size={wide ? 32 : 36} />
        {wide ? <Txt style={{ fontSize: 17, lineHeight: 22, fontWeight: '700', letterSpacing: -0.3 }}>SignalHub</Txt> : null}
      </View>
      <View accessibilityRole="tablist" style={{ paddingHorizontal: wide ? 12 : 8, gap: 3, flex: 1 }}>{items}</View>

      {wide ? (
        <View style={{ padding: 12, gap: 12, borderTopWidth: 1, borderColor: c.border }}>
          {followsTeams ? null : (
            <Segmented
              stretch
              value={appearance === 'system' ? 'system' : appearance}
              onChange={setAppearance}
              options={[
                { id: 'light', label: 'Light', icon: 'sun' },
                { id: 'dark', label: 'Dark', icon: 'moon' },
              ]}
            />
          )}
          <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10, paddingLeft: 4 }}>
            <View style={{ width: 34, height: 34, borderRadius: 17, backgroundColor: c.accentSoft, alignItems: 'center', justifyContent: 'center' }}>
              <Txt v="caption" tone="accent" style={{ fontWeight: '700' }}>{initials(name)}</Txt>
            </View>
            <View style={{ flex: 1 }}>
              <Txt v="small" numberOfLines={1} style={{ fontWeight: '600' }}>{name}</Txt>
              {user?.displayName ? <Txt v="caption" tone="faint" numberOfLines={1} style={{ fontWeight: '400' }}>{user.email}</Txt> : null}
            </View>
            <IconButton icon="log-out" label="Sign out" onPress={askSignOut} size={32} />
          </View>
        </View>
      ) : null}
    </View>
  );
}
