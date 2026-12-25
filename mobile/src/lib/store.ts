// In simple words: A small tool to share one value across the whole app.

import { useSyncExternalStore } from 'react';

/** A value shared by the whole app: get() works anywhere, use() keeps a component up to date. */
export function createStore<T>(value: T) {
  const listeners = new Set<() => void>();
  const get = () => value;
  const subscribe = (listener: () => void) => {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  };
  return {
    get,
    set(next: T) {
      value = next;
      listeners.forEach((listener) => listener());
    },
    use: () => useSyncExternalStore(subscribe, get, get),
  };
}
