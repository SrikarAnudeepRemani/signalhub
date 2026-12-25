// In simple words: Connects our website to Microsoft Teams: it checks if we are inside Teams, follows its theme
// and opens sign-in windows.

// Microsoft Teams personal-tab integration (web build only).
import { app, authentication } from '@microsoft/teams-js';

let inTeams = false;

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return Promise.race([p, new Promise<T>((_, reject) => setTimeout(() => reject(new Error('timeout')), ms))]);
}

let starting: Promise<boolean> | null = null;
let onTheme: ((dark: boolean) => void) | null = null;
const isDarkTheme = (theme?: string) => theme === 'dark' || theme === 'contrast' || theme === 'glass';

async function start(): Promise<boolean> {
  try {
    await withTimeout(app.initialize(), 4000);
  } catch {
    return false;
  }
  inTeams = true;
  try {
    sessionStorage.setItem('signalhub.inTeams', '1');
  } catch {}
  app.registerOnThemeChangeHandler((theme) => onTheme?.(isDarkTheme(theme)));
  app.getContext().then((context) => onTheme?.(isDarkTheme(context.app.theme)), () => {});
  return true;
}

/** Called by the /teams entry route (the tab's contentUrl). Safe to call more than once. */
export function initTeams(): Promise<boolean> {
  starting ??= start().then((ok) => {
    if (!ok) starting = null;
    return ok;
  });
  return starting;
}

/** Reports light or dark as chosen in Teams, and again whenever the person changes it there. */
export function onTeamsTheme(listener: (dark: boolean) => void): () => void {
  onTheme = listener;
  if (isInTeams()) void initTeams(); // the tab was reloaded on another page than /teams
  return () => {
    onTheme = null;
  };
}

export function isInTeams(): boolean {
  if (inTeams) return true;
  try {
    return sessionStorage.getItem('signalhub.inTeams') === '1';
  } catch {
    return false;
  }
}

/** Provider sign-in pages refuse to render inside the Teams iframe, so Teams opens them in a popup. */
export async function authenticateInTeams(authUrl: string): Promise<void> {
  const start = `${window.location.origin}/auth-start?u=${encodeURIComponent(authUrl)}`;
  try {
    await authentication.authenticate({ url: start, width: 600, height: 720 });
  } catch {
    // popup closed by the user or failed; the live status board shows the real outcome
  }
}

/** Runs inside the popup after the OAuth redirect: tell Teams to close it. */
export async function notifyTeamsAuth(ok: boolean): Promise<boolean> {
  try {
    await withTimeout(app.initialize(), 3000);
    if (ok) authentication.notifySuccess('connected');
    else authentication.notifyFailure('cancelled');
    return true;
  } catch {
    return false;
  }
}
