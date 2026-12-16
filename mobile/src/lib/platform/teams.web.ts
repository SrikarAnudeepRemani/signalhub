// Microsoft Teams personal-tab integration (web build only).
import { app, authentication } from '@microsoft/teams-js';

let inTeams = false;

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return Promise.race([p, new Promise<T>((_, reject) => setTimeout(() => reject(new Error('timeout')), ms))]);
}

/** Called by the /teams entry route (the tab's contentUrl). */
export async function initTeams(): Promise<boolean> {
  try {
    await withTimeout(app.initialize(), 4000);
    inTeams = true;
    try {
      sessionStorage.setItem('signalhub.inTeams', '1');
    } catch {}
  } catch {
    inTeams = false;
  }
  return inTeams;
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
