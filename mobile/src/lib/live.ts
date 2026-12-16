import { collection, limit, onSnapshot, orderBy, query, where } from 'firebase/firestore';
import { useEffect, useState } from 'react';

import { db } from './firebase';
import type { Category, Connection, Item, SignalId } from './types';

/** Live status board: users/{uid}/connections (updates the instant the backend writes). */
export function useConnections(uid?: string | null) {
  const [connections, setConnections] = useState<Partial<Record<SignalId, Connection>>>({});
  const [ready, setReady] = useState(false);
  const [live, setLive] = useState(true);
  useEffect(() => {
    if (!uid) return;
    return onSnapshot(
      collection(db, 'users', uid, 'connections'),
      { includeMetadataChanges: true }, // also tells us when the live connection drops or comes back
      (snap) => {
        setLive(!snap.metadata.fromCache);
        const next: Partial<Record<SignalId, Connection>> = {};
        snap.forEach((d) => {
          next[d.id as SignalId] = d.data() as Connection;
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
