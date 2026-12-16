import { onAuthStateChanged, signInWithEmailAndPassword, signOut, type User } from 'firebase/auth';
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

import { api } from './api';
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

export const signOutUser = () => signOut(auth);
