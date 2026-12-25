// In simple words: The phone app does not run inside Teams, so these functions do nothing here.

// Native stub: the Microsoft Teams integration only exists in the web build (Teams personal tab).
export async function initTeams(): Promise<boolean> {
  return false;
}

export function onTeamsTheme(_listener: (dark: boolean) => void): () => void {
  return () => {};
}

export function isInTeams(): boolean {
  return false;
}

export async function authenticateInTeams(_authUrl: string): Promise<void> {}

export async function notifyTeamsAuth(_ok: boolean): Promise<boolean> {
  return false;
}
