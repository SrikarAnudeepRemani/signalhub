// Design tokens and the light / dark theme. Screens read colours through useTheme(), never as constants.
import AsyncStorage from '@react-native-async-storage/async-storage';
import * as SystemUI from 'expo-system-ui';
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { Platform, useColorScheme } from 'react-native';

import { onTeamsTheme } from '@/lib/platform/teams';
import type { Category } from '@/lib/types';

const light = {
  bg: '#F5F7FA',
  surface: '#FFFFFF',
  sunken: '#F0F3F8',
  /** The chosen option on a `sunken` switch. */
  raised: '#FFFFFF',
  hover: '#F6F8FC',
  border: '#E2E7EF',
  borderStrong: '#CBD3DF',
  text: '#0F1F3D',
  muted: '#4D5B75',
  faint: '#5F6C84',
  primary: '#12284C',
  primaryHover: '#1E3C6D',
  onPrimary: '#FFFFFF',
  accent: '#1F5BD8',
  accentSoft: '#EAF0FD',
  good: '#167A43',
  goodSoft: '#E6F6EC',
  goodDot: '#1FA85B',
  warn: '#97520A',
  warnSoft: '#FDF2E1',
  warnDot: '#E29019',
  bad: '#B3261E',
  badSoft: '#FCEBEA',
  badDot: '#DC3B32',
  overlay: 'rgba(15, 31, 61, 0.45)',
  shadow: '0px 1px 2px rgba(15, 31, 61, 0.05)',
  shadowRaised: '0px 12px 32px rgba(15, 31, 61, 0.18)',
  /** Chart colours, checked for colour-blind readers against `surface`. */
  category: { messaging: '#257DE0', email: '#F47230', voice: '#00B894', calendar: '#F2A600' } as Record<Category, string>,
};

export type Palette = typeof light;

const dark: Palette = {
  bg: '#0B1220',
  surface: '#121B2E',
  sunken: '#1A253B',
  raised: '#304062',
  hover: '#17223A',
  border: '#24314B',
  borderStrong: '#3A4A69',
  text: '#E9EEF7',
  muted: '#A9B5CA',
  faint: '#8A98B2',
  primary: '#2E69E6',
  primaryHover: '#265BCB',
  onPrimary: '#FFFFFF',
  accent: '#7DA8FF',
  accentSoft: '#1B2C50',
  good: '#5BD894',
  goodSoft: '#12301F',
  goodDot: '#34C26E',
  warn: '#F5B95A',
  warnSoft: '#36270F',
  warnDot: '#E9A13B',
  bad: '#FF9A91',
  badSoft: '#3B1A1B',
  badDot: '#F0655B',
  overlay: 'rgba(3, 7, 16, 0.66)',
  shadow: '0px 1px 2px rgba(0, 0, 0, 0.25)',
  shadowRaised: '0px 12px 32px rgba(0, 0, 0, 0.5)',
  category: { messaging: '#338CED', email: '#E76624', voice: '#00A888', calendar: '#D28E05' },
};

export const radius = { sm: 8, md: 10, lg: 14, full: 999 };

/** One variable font file (Inter). The web list adds system fonts for scripts Inter does not cover. */
export const FONT = Platform.select({ web: 'Inter, system-ui, -apple-system, "Segoe UI", sans-serif', default: 'Inter' });
export const MONO = Platform.select({ web: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace', default: 'monospace' });

export type Appearance = 'light' | 'dark' | 'system';
const KEY = 'signalhub.appearance';
const isAppearance = (v: unknown): v is Appearance => v === 'light' || v === 'dark' || v === 'system';

function savedOnWeb(): Appearance | null {
  if (Platform.OS !== 'web') return null;
  try {
    const value = localStorage.getItem(KEY); // same storage AsyncStorage uses, but readable before the first paint
    return isAppearance(value) ? value : null;
  } catch {
    return null; // storage can be blocked inside an iframe
  }
}

type Theme = {
  c: Palette;
  dark: boolean;
  appearance: Appearance;
  setAppearance: (a: Appearance) => void;
  /** Inside Microsoft Teams the Teams theme wins, so the switch is hidden. */
  followsTeams: boolean;
};

const ThemeContext = createContext<Theme>({ c: light, dark: false, appearance: 'light', setAppearance: () => {}, followsTeams: false });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [appearance, setChoice] = useState<Appearance>(() => savedOnWeb() ?? 'light');
  const [teamsDark, setTeamsDark] = useState<boolean | null>(null);
  const systemDark = useColorScheme() === 'dark';

  useEffect(() => {
    if (Platform.OS !== 'web') {
      AsyncStorage.getItem(KEY)
        .then((v) => isAppearance(v) && setChoice(v))
        .catch(() => {});
    }
    return onTeamsTheme(setTeamsDark);
  }, []);

  const isDark = teamsDark ?? (appearance === 'system' ? systemDark : appearance === 'dark');
  const c = isDark ? dark : light;

  useEffect(() => {
    // The area behind the app: bounce scrolling, the keyboard gap and the browser's own bars
    SystemUI.setBackgroundColorAsync(c.bg).catch(() => {});
    if (Platform.OS === 'web') {
      document.documentElement.style.colorScheme = isDark ? 'dark' : 'light';
      document.documentElement.style.backgroundColor = c.bg;
      document.querySelector('meta[name="theme-color"]')?.setAttribute('content', c.bg);
    }
  }, [c, isDark]);

  const value = useMemo<Theme>(
    () => ({
      c,
      dark: isDark,
      appearance,
      setAppearance: (a) => {
        setChoice(a);
        AsyncStorage.setItem(KEY, a).catch(() => {});
      },
      followsTeams: teamsDark !== null,
    }),
    [c, isDark, appearance, teamsDark],
  );
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export const useTheme = () => useContext(ThemeContext);
