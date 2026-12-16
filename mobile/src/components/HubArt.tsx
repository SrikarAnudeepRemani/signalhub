// Sign-in picture: the eight signals around the hub, with small dots travelling into the centre.
import { useEffect, useRef } from 'react';
import { Animated, Easing, Platform, View } from 'react-native';
import Svg, { Circle, Line } from 'react-native-svg';

import { useReducedMotion } from '@/lib/motion';
import { SIGNALS } from '@/lib/signals';
import type { Category } from '@/lib/types';

import { Mark, SignalLogo } from './SignalLogo';

const DOT: Record<Category, string> = { messaging: '#4C9BF0', email: '#FF8A4C', voice: '#1FCFA9', calendar: '#FFC24B' };

export function HubArt({ size = 360 }: { size?: number }) {
  const tile = Math.round(size * 0.155);
  const ring = (size - tile) / 2;
  const mid = size / 2;
  const points = SIGNALS.map((s, i) => {
    const angle = ((i * 45 + 22.5 - 90) * Math.PI) / 180;
    return { ...s, x: mid + ring * Math.cos(angle), y: mid + ring * Math.sin(angle) };
  });
  return (
    <View style={{ width: size, height: size }} accessibilityRole="image" accessibilityLabel="Eight apps send their signals to one hub">
      <Svg width={size} height={size} style={{ position: 'absolute' }}>
        <Circle cx={mid} cy={mid} r={ring} stroke="rgba(255,255,255,0.10)" strokeWidth={1} fill="none" />
        <Circle cx={mid} cy={mid} r={ring * 0.56} stroke="rgba(255,255,255,0.07)" strokeWidth={1} fill="none" />
        {points.map((p) => <Line key={p.id} x1={p.x} y1={p.y} x2={mid} y2={mid} stroke="rgba(255,255,255,0.16)" strokeWidth={1.2} />)}
      </Svg>
      {points.map((p, i) => <Traveller key={p.id} from={[p.x, p.y]} to={[mid, mid]} color={DOT[p.category]} order={i} />)}
      {points.map((p) => (
        <View key={p.id} style={{ position: 'absolute', left: p.x - tile / 2, top: p.y - tile / 2 }}><SignalLogo signal={p.id} size={tile} /></View>
      ))}
      <View style={{ position: 'absolute', left: mid - size * 0.115, top: mid - size * 0.115, borderRadius: size * 0.06, boxShadow: '0px 0px 0px 10px rgba(76, 155, 240, 0.14)' }}>
        <Mark size={Math.round(size * 0.23)} />
      </View>
    </View>
  );
}

function Traveller({ from, to, color, order }: { from: [number, number]; to: [number, number]; color: string; order: number }) {
  const still = useReducedMotion();
  const t = useRef(new Animated.Value(0)).current;
  useEffect(() => {
    if (still) return;
    const loop = Animated.loop(
      Animated.sequence([
        Animated.delay(((order * 5) % 8) * 420),
        Animated.timing(t, { toValue: 1, duration: 1500, easing: Easing.inOut(Easing.quad), useNativeDriver: Platform.OS !== 'web' }),
        Animated.timing(t, { toValue: 0, duration: 0, useNativeDriver: Platform.OS !== 'web' }),
        Animated.delay((7 - ((order * 5) % 8)) * 420),
      ]),
    );
    loop.start();
    return () => loop.stop();
  }, [still, t, order]);
  if (still) return null;
  return (
    <Animated.View
      style={{
        position: 'absolute', left: from[0] - 4, top: from[1] - 4, width: 8, height: 8, borderRadius: 4, backgroundColor: color,
        opacity: t.interpolate({ inputRange: [0, 0.12, 0.85, 1], outputRange: [0, 1, 1, 0] }),
        transform: [
          { translateX: t.interpolate({ inputRange: [0, 1], outputRange: [0, to[0] - from[0]] }) },
          { translateY: t.interpolate({ inputRange: [0, 1], outputRange: [0, to[1] - from[1]] }) },
        ],
      }}
    />
  );
}
