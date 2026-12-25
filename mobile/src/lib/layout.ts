// In simple words: Decides how the pages fit on a phone, a tablet or a computer.

import { useWindowDimensions } from 'react-native';

export const SIDEBAR = 236; // computer: menu with names
export const RAIL = 78; // tablet and the Teams tab: icons
const MAX_CONTENT = 1200;

/** One place that decides how pages use the screen: phone, tablet or computer. */
export function useLayout() {
  const { width } = useWindowDimensions();
  const phone = width < 720;
  const wide = width >= 1120;
  const nav = phone ? 0 : wide ? SIDEBAR : RAIL;
  const pad = phone ? 16 : wide ? 32 : 24;
  return { phone, wide, nav, pad, max: MAX_CONTENT + pad * 2, content: Math.min(MAX_CONTENT, width - nav - pad * 2) };
}
