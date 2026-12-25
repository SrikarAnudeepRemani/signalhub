// In simple words: Keeps the user signed in on the website and in Teams.

// Web (browser + Microsoft Teams tab): default browser persistence.
import type { FirebaseApp } from 'firebase/app';
import { getAuth, type Auth } from 'firebase/auth';

export function createAuth(app: FirebaseApp): Auth {
  return getAuth(app);
}
