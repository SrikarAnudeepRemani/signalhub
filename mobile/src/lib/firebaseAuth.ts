// In simple words: Keeps the user signed in on a phone, also after the app is closed.

// Native (iOS / Android): persist the Firebase session in AsyncStorage.
// getReactNativePersistence only exists in @firebase/auth's "react-native" build; the `firebase/auth`
// umbrella re-exports that same module at runtime, so both imports share one Auth instance.
import { getAuth, getReactNativePersistence, initializeAuth, type Auth, type Persistence } from '@firebase/auth';
import AsyncStorage from '@react-native-async-storage/async-storage';
import type { FirebaseApp } from 'firebase/app';

// TypeScript resolves @firebase/auth's top-level "types" (browser) entry before the "react-native"
// one, so declare the RN-only export that Metro actually loads at runtime.
declare module '@firebase/auth' {
  export function getReactNativePersistence(storage: typeof AsyncStorage): Persistence;
}

export function createAuth(app: FirebaseApp): Auth {
  try {
    return initializeAuth(app, { persistence: getReactNativePersistence(AsyncStorage) });
  } catch {
    return getAuth(app); // already initialised (fast refresh)
  }
}
