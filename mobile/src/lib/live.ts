// In simple words: The live updates. The app listens to Firestore, so new items and status changes appear
// without a refresh.

import { collection, limit, onSnapshot, orderBy, query, where } from 'firebase/firestore';
import { useEffect, useState } from 'react';

import { db } from './firebase';
import type { Category, Connection, Connections, Item } from './types';

/** Live status board: users/{uid}/connections (updates the instant the server writes). */
export function useConnections(uid?: string | null) {
  const [connections, setConnections] = useState<Connections>({});
  const [ready, setReady] = useState(false);
  const [live, setLive] = useState(true);
  useEffect(() => {
    if (!uid) return;
    return onSnapshot(
      collection(db, 'users', uid, 'connections'),
      { includeMetadataChanges: true }, // also tells us when the live connection drops or comes back
      (snap) => {
        setLive(!snap.metadata.fromCache);
        const next: Connections = {};
        snap.forEach((d) => {
          next[d.id] = d.data() as Connection;
        });
        setConnections(next);
        setReady(true);
      },
      (err) => console.warn('connections listener', err),
    );
  }, [uid]);
  return { connections, ready, live };
}

/** Live feed: newest captured items, optionally filtered by category. */
export function useItems(uid?: string | null, category?: Category | null, max = 100) {
  const [items, setItems] = useState<Item[]>([]);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (!uid) return;
    setReady(false);
    const base = collection(db, 'users', uid, 'items');
    const q = category
      ? query(base, where('category', '==', category), orderBy('occurredAt', 'desc'), limit(max))
      : query(base, orderBy('occurredAt', 'desc'), limit(max));
    return onSnapshot(
      q,
      (snap) => {
        setItems(snap.docs.map((d) => ({ ...(d.data() as Item), id: d.id })));
        setReady(true);
      },
      (err) => console.warn('items listener', err),
    );
  }, [uid, category, max]);
  return { items, ready };
}
