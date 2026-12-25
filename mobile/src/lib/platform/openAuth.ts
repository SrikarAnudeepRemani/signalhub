// In simple words: Opens the provider's sign-in window on a phone.

// Native: system auth session (ASWebAuthenticationSession / Custom Tabs), returns to signalhub://connected
import * as Linking from 'expo-linking';
import * as WebBrowser from 'expo-web-browser';

export function authReturnUrl(): string {
  return Linking.createURL('connected');
}

export async function openAuth(url: string, returnTo: string): Promise<string> {
  const result = await WebBrowser.openAuthSessionAsync(url, returnTo);
  return result.type;
}
