// In simple words: The basic building blocks, such as buttons, cards and text fields. Every page uses them, so
// the app looks the same everywhere.

// Shared building blocks. Every page is made from these, so a change here changes the whole app.
import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Animated,
  Easing,
  Platform,
  Pressable,
  ScrollView,
  Text,
  TextInput,
  View,
  type PressableProps,
  type PressableStateCallbackType,
  type StyleProp,
  type TextInputProps,
  type TextProps,
  type TextStyle,
  type ViewStyle,
} from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useLayout } from '@/lib/layout';
import { useReducedMotion } from '@/lib/motion';
import { FONT, radius, useTheme, type Palette } from '@/theme';

import { Icon, type IconName } from './Icon';
import { Mark } from './SignalLogo';

const TYPE = {
  display: { fontSize: 28, lineHeight: 34, fontWeight: '700', letterSpacing: -0.6 },
  title: { fontSize: 23, lineHeight: 29, fontWeight: '700', letterSpacing: -0.4 },
  heading: { fontSize: 15, lineHeight: 21, fontWeight: '600', letterSpacing: -0.1 },
  strong: { fontSize: 14, lineHeight: 20, fontWeight: '600' },
  body: { fontSize: 14, lineHeight: 21, fontWeight: '400' },
  small: { fontSize: 13, lineHeight: 19, fontWeight: '400' },
  caption: { fontSize: 12, lineHeight: 16, fontWeight: '500' },
} satisfies Record<string, TextStyle>;

export type Tone = 'text' | 'muted' | 'faint' | 'accent' | 'good' | 'warn' | 'bad' | 'onPrimary';

export function Txt({ v = 'body', tone = 'text', style, ...rest }: TextProps & { v?: keyof typeof TYPE; tone?: Tone }) {
  const { c } = useTheme();
  return <Text {...rest} style={[TYPE[v], { color: c[tone], fontFamily: FONT }, style]} />;
}

/** react-native-web adds `hovered`, which React Native's own types leave out. */
export type Interaction = PressableStateCallbackType & { hovered?: boolean };

export function Press({ style, ...rest }: Omit<PressableProps, 'style'> & { style?: (s: Interaction) => StyleProp<ViewStyle> }) {
  return <Pressable accessibilityRole="button" {...rest} style={style as PressableProps['style']} />;
}

type ButtonProps = {
  title: string;
  /** What a screen reader says, when the title alone is unclear ("Connect Slack"). */
  label?: string;
  onPress?: () => void;
  variant?: 'primary' | 'secondary' | 'danger' | 'ghost';
  icon?: IconName;
  loading?: boolean;
  disabled?: boolean;
  small?: boolean;
  /** Lines the text up with the edge of the card it sits in (ghost buttons have no visible edge). */
  flush?: boolean;
  style?: StyleProp<ViewStyle>;
};

export function Button({ title, label, onPress, variant = 'primary', icon, loading, disabled, small, flush, style }: ButtonProps) {
  const { c } = useTheme();
  const look = {
    primary: { bg: c.primary, over: c.primaryHover, fg: c.onPrimary, line: c.primary },
    secondary: { bg: c.surface, over: c.hover, fg: c.text, line: c.borderStrong },
    danger: { bg: c.surface, over: c.badSoft, fg: c.bad, line: c.borderStrong },
    ghost: { bg: 'transparent', over: c.sunken, fg: c.accent, line: 'transparent' },
  }[variant];
  return (
    <Press
      onPress={onPress}
      disabled={disabled || loading}
      accessibilityLabel={label ?? title}
      accessibilityState={{ disabled: !!disabled, busy: !!loading }}
      style={({ pressed, hovered }) => [
        {
          flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 7, borderRadius: radius.md, borderWidth: 1,
          minHeight: small ? 34 : 44, paddingHorizontal: small ? 12 : 18,
          backgroundColor: hovered || pressed ? look.over : look.bg, borderColor: look.line, opacity: disabled ? 0.45 : pressed ? 0.85 : 1, marginRight: flush ? -12 : 0,
        },
        style,
      ]}
    >
      {loading ? <ActivityIndicator size="small" color={look.fg} /> : icon ? <Icon name={icon} size={small ? 15 : 17} color={look.fg} /> : null}
      <Text numberOfLines={1} style={{ fontFamily: FONT, fontSize: small ? 13 : 15, fontWeight: '600', color: look.fg }}>{title}</Text>
    </Press>
  );
}

export function IconButton({ icon, label, onPress, size = 36 }: { icon: IconName; label: string; onPress: () => void; size?: number }) {
  const { c } = useTheme();
  return (
    <Press
      onPress={onPress}
      accessibilityLabel={label}
      hitSlop={6}
      style={({ hovered, pressed }) => ({ width: size, height: size, borderRadius: radius.md, alignItems: 'center', justifyContent: 'center', backgroundColor: hovered || pressed ? c.sunken : 'transparent' })}
    >
      <Icon name={icon} size={18} color={c.muted} />
    </Press>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const { c } = useTheme();
  return (
    <View style={[{ backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: c.border, padding: 18, boxShadow: c.shadow }, style]}>
      {children}
    </View>
  );
}

/** Card with a heading row, used for every block on the Overview and Settings pages. */
export function Panel({ title, note, right, children, style }: { title: string; note?: string; right?: ReactNode; children: ReactNode; style?: StyleProp<ViewStyle> }) {
  return (
    <Card style={style}>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12, minHeight: 28, marginBottom: 12 }}>
        <View style={{ flexShrink: 1 }}>
          <Txt v="heading" accessibilityRole="header">{title}</Txt>
          {note ? <Txt v="caption" tone="faint" style={{ marginTop: 2 }}>{note}</Txt> : null}
        </View>
        {right}
      </View>
      {children}
    </Card>
  );
}

export type PillTone = 'good' | 'warn' | 'bad' | 'idle';
const pillColors = (c: Palette, tone: PillTone) =>
  ({
    good: [c.goodSoft, c.goodDot, 'good'],
    warn: [c.warnSoft, c.warnDot, 'warn'],
    bad: [c.badSoft, c.badDot, 'bad'],
    idle: [c.sunken, c.borderStrong, 'muted'],
  })[tone] as [string, string, Tone];

export function Dot({ color, size = 8 }: { color: string; size?: number }) {
  return <View style={{ width: size, height: size, borderRadius: size, backgroundColor: color }} />;
}

export function Pill({ label, tone }: { label: string; tone: PillTone }) {
  const { c } = useTheme();
  const [bg, dot, text] = pillColors(c, tone);
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, backgroundColor: bg, borderRadius: radius.full, paddingHorizontal: 9, paddingVertical: 4, alignSelf: 'flex-start' }}>
      <Dot color={dot} size={7} />
      <Txt v="caption" tone={text} numberOfLines={1} style={{ fontWeight: '600' }}>{label}</Txt>
    </View>
  );
}

export function Field({ label, help, error, style, ...props }: TextInputProps & { label: string; help?: ReactNode; error?: boolean }) {
  const { c } = useTheme();
  const [focused, setFocused] = useState(false);
  return (
    <View style={[{ marginBottom: 16 }, style as StyleProp<ViewStyle>]}>
      <Txt v="strong" style={{ marginBottom: 6 }}>{label}</Txt>
      <TextInput
        accessibilityLabel={label}
        placeholderTextColor={c.faint}
        autoCorrect={false}
        {...props}
        onFocus={(e) => {
          setFocused(true);
          props.onFocus?.(e);
        }}
        onBlur={(e) => {
          setFocused(false);
          props.onBlur?.(e);
        }}
        style={inputStyle(c, focused, error)}
      />
      {typeof help === 'string' ? <Txt v="small" tone="faint" style={{ marginTop: 6 }}>{help}</Txt> : help}
    </View>
  );
}

/** 16 px text: anything smaller makes iPhones zoom in when the field gets focus. */
export const inputStyle = (c: Palette, focused: boolean, error?: boolean): TextStyle =>
  ({
    fontFamily: FONT, fontSize: 16, color: c.text, backgroundColor: c.surface, borderWidth: 1, borderRadius: radius.md, minHeight: 44,
    paddingHorizontal: 12, paddingVertical: 10, borderColor: error ? c.bad : focused ? c.accent : c.borderStrong,
    ...(Platform.OS === 'web' ? { outlineStyle: 'none', boxShadow: focused ? `0px 0px 0px 3px ${c.accentSoft}` : undefined } : null),
  }) as TextStyle;

export function ErrorText({ children }: { children?: string | null }) {
  const { c } = useTheme();
  if (!children) return null;
  return (
    <View accessibilityRole="alert" style={{ flexDirection: 'row', gap: 8, backgroundColor: c.badSoft, borderRadius: radius.md, padding: 12, marginBottom: 14 }}>
      <View style={{ paddingTop: 2 }}><Icon name="circle-alert" size={16} color={c.bad} /></View>
      <Txt v="small" tone="bad" style={{ flex: 1 }}>{children}</Txt>
    </View>
  );
}

/** Two to four choices where exactly one is on: the chart range, light or dark, which mailbox. */
export function Segmented<T extends string>({ options, value, onChange, stretch }: { options: { id: T; label: string; icon?: IconName }[]; value: T; onChange: (v: T) => void; stretch?: boolean }) {
  const { c } = useTheme();
  return (
    <View accessibilityRole="radiogroup" style={{ flexDirection: 'row', backgroundColor: c.sunken, borderRadius: radius.md, padding: 3, gap: 2, alignSelf: stretch ? 'stretch' : 'flex-start' }}>
      {options.map((o) => {
        const on = o.id === value;
        return (
          <Press
            key={o.id}
            accessibilityRole="radio"
            accessibilityState={{ checked: on }}
            onPress={() => onChange(o.id)}
            style={({ hovered }) => ({
              flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, minHeight: 32, paddingHorizontal: 12, borderRadius: radius.sm,
              flexGrow: stretch ? 1 : 0, flexShrink: 1, backgroundColor: on ? c.raised : hovered ? c.hover : 'transparent', boxShadow: on ? c.shadow : undefined,
            })}
          >
            {o.icon ? <Icon name={o.icon} size={15} color={on ? c.text : c.muted} /> : null}
            <Txt v="small" tone={on ? 'text' : 'muted'} numberOfLines={1} style={{ fontWeight: '600' }}>{o.label}</Txt>
          </Press>
        );
      })}
    </View>
  );
}

/** Grey block shown while data loads, sized like the content that replaces it. */
export function Skeleton({ height, width = '100%', style }: { height: number; width?: ViewStyle['width']; style?: StyleProp<ViewStyle> }) {
  const { c } = useTheme();
  const still = useReducedMotion();
  const pulse = useRef(new Animated.Value(1)).current;
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.timing(pulse, { toValue: 0.45, duration: 700, easing: Easing.inOut(Easing.ease), useNativeDriver: Platform.OS !== 'web' }),
        Animated.timing(pulse, { toValue: 1, duration: 700, easing: Easing.inOut(Easing.ease), useNativeDriver: Platform.OS !== 'web' }),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [pulse, still]);
  return <Animated.View style={[{ height, width, borderRadius: radius.sm, backgroundColor: c.sunken, opacity: pulse }, style]} />;
}

export function Empty({ icon, title, text, action }: { icon: IconName; title: string; text: string; action?: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={{ alignItems: 'center', paddingVertical: 30, paddingHorizontal: 12 }}>
      <View style={{ width: 46, height: 46, borderRadius: 23, backgroundColor: c.sunken, alignItems: 'center', justifyContent: 'center', marginBottom: 12 }}>
        <Icon name={icon} size={20} color={c.muted} />
      </View>
      <Txt v="strong" style={{ textAlign: 'center' }}>{title}</Txt>
      <Txt v="small" tone="muted" style={{ textAlign: 'center', marginTop: 4, maxWidth: 340 }}>{text}</Txt>
      {action ? <View style={{ marginTop: 16 }}>{action}</View> : null}
    </View>
  );
}

/** Shows the true state of the live connection to the database, not a decoration. */
export function LivePill({ live }: { live: boolean }) {
  return <Pill tone={live ? 'good' : 'warn'} label={live ? 'Live' : 'Reconnecting'} />;
}

type PageProps = { title: string; subtitle?: string; right?: ReactNode; children: ReactNode; fixed?: boolean };

/** Page frame: title row, side margins and maximum width. `fixed` pages scroll their own lists. */
export function Page({ title, subtitle, right, children, fixed }: PageProps) {
  const { c } = useTheme();
  const { phone, pad, max } = useLayout();
  const insets = useSafeAreaInsets();
  const inner: ViewStyle = { width: '100%', maxWidth: max, alignSelf: 'center', paddingHorizontal: pad, paddingTop: (phone ? 14 : 28) + insets.top };
  const header = (
    <View style={{ marginBottom: phone ? 16 : 22 }}>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 11 }}>
        {phone ? <Mark size={32} /> : null}
        <Txt v="title" accessibilityRole="header" numberOfLines={1} style={{ flex: 1, fontSize: phone ? 21 : 23 }}>{title}</Txt>
        {right}
      </View>
      {subtitle ? <Txt v="small" tone="muted" style={{ marginTop: phone ? 10 : 2, maxWidth: 900 }}>{subtitle}</Txt> : null}
    </View>
  );
  if (fixed) {
    return (
      <View style={{ flex: 1, backgroundColor: c.bg }}>
        <View style={[inner, { flex: 1 }]}>
          {header}
          {children}
        </View>
      </View>
    );
  }
  return (
    <ScrollView style={{ flex: 1, backgroundColor: c.bg }} contentContainerStyle={[inner, { paddingBottom: 36 }]} keyboardShouldPersistTaps="handled">
      {header}
      {children}
    </ScrollView>
  );
}
