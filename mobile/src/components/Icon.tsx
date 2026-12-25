// In simple words: Draws one icon by its name.

import type { ColorValue } from 'react-native';
import Svg, { Circle, Ellipse, Line, Path, Polygon, Polyline, Rect } from 'react-native-svg';

import { ICONS, type IconName } from './icons';

const SHAPE = { path: Path, circle: Circle, rect: Rect, line: Line, polyline: Polyline, polygon: Polygon, ellipse: Ellipse };

export type { IconName };

/** Decorative: the text or label next to an icon always carries the meaning. */
export function Icon({ name, size = 18, color, stroke = 2 }: { name: IconName; size?: number; color: ColorValue; stroke?: number }) {
  return (
    <Svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke={color} strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round">
      {(ICONS[name] ?? ICONS.radio).map(([shape, attributes], i) => {
        const Shape = SHAPE[shape] as typeof Path;
        return <Shape key={i} {...attributes} />;
      })}
    </Svg>
  );
}
