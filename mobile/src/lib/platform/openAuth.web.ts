// In simple words: Opens the provider's sign-in window on the website and in Teams.

// Web + Teams tab: popup window (Teams authenticate() inside Teams).
import { authenticateInTeams, isInTeams } from './teams';

export function authReturnUrl(): string {
  return `${window.location.origin}/connected${isInTeams() ? '?teams=1' : ''}`;
}

export async function openAuth(url: string, _returnTo: string): Promise<string> {
  if (isInTeams()) {
    await authenticateInTeams(url);
    return 'opened';
  }
  const popup = window.open(url, 'signalhub-connect', 'width=560,height=760');
  if (!popup) window.location.href = url;
  return 'opened';
}
