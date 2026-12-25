// In simple words: Login, register, password reset and sign out. The login uses Firebase. Register goes through
// our server, because it checks the limit of 100 users.

import { onAuthStateChanged, sendPasswordResetEmail, signInWithEmailAndPassword, signOut, type User } from 'firebase/auth';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

import { api, errorMessage } from './api';
import { auth } from './firebase';

type AuthState = { user: User | null; loading: boolean };
const AuthContext = createContext<AuthState>({ user: null, loading: true });

export function AuthProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ user: auth.currentUser, loading: true });
  useEffect(() => onAuthStateChanged(auth, (user) => setState({ user, loading: false })), []);
  return <AuthContext.Provider value={state}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

/** Registration goes through the API (enforces the 100-user cap), then we sign in with Firebase. */
export async function register(email: string, password: string, displayName: string) {
  await api('/v1/auth/register', { json: { email, password, displayName }, anonymous: true });
  await signInWithEmailAndPassword(auth, email.trim().toLowerCase(), password);
}

export const signIn = (email: string, password: string) =>
  signInWithEmailAndPassword(auth, email.trim().toLowerCase(), password);

export const resetPassword = (email: string) => sendPasswordResetEmail(auth, email.trim().toLowerCase());

export const signOutUser = () => signOut(auth);

const AUTH_ERRORS: Record<string, string> = {
  'auth/invalid-credential': 'The email or password is not right.',
  'auth/invalid-email': 'This does not look like an email address.',
  'auth/user-disabled': 'This account is switched off.',
  'auth/too-many-requests': 'Too many tries. Wait a few minutes, or set a new password.',
  'auth/network-request-failed': 'There is no connection. Check your internet and try again.',
};

export function authErrorMessage(e: unknown): string {
  const code = (e as { code?: string } | null)?.code ?? '';
  return AUTH_ERRORS[code] ?? errorMessage(e);
}
