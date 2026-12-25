// In simple words: Opens our questions and short messages from anywhere in the app, and opens links.

// Questions and short messages shown by the app itself (components/Overlays.tsx). The browser's own
// pop-ups are not used because Microsoft Teams can block them inside a tab.
import { Linking, Platform } from 'react-native';

import { createStore } from './store';

export type ToastTone = 'info' | 'good' | 'bad';
export type Dialog = { title: string; message: string; ok: string; destructive: boolean; answer: (ok: boolean) => void };
export type Toast = { id: number; title: string; message?: string; tone: ToastTone };
type Overlays = { dialog: Dialog | null; toasts: Toast[] };

const store = createStore<Overlays>({ dialog: null, toasts: [] });
const update = (next: Partial<Overlays>) => store.set({ ...store.get(), ...next });
export const useOverlays = store.use;
let lastId = 0;

export function confirmAction(title: string, message: string, ok = 'OK', destructive = false): Promise<boolean> {
  store.get().dialog?.answer(false);
  return new Promise((resolve) => {
    const answer = (value: boolean) => {
      update({ dialog: null });
      resolve(value);
    };
    update({ dialog: { title, message, ok, destructive, answer } });
  });
}

export function dismissToast(id: number) {
  update({ toasts: store.get().toasts.filter((t) => t.id !== id) });
}

export function notify(title: string, message?: string, tone: ToastTone = 'info') {
  const id = ++lastId;
  update({ toasts: [...store.get().toasts.slice(-2), { id, title, message, tone }] });
  setTimeout(() => dismissToast(id), tone === 'bad' ? 9000 : 4500);
}

export async function openUrl(url?: string | null) {
  if (!url) return;
  if (Platform.OS === 'web') {
    window.open(url, '_blank', 'noopener');
    return;
  }
  try {
    await Linking.openURL(url);
  } catch {
    notify('Cannot open this link', url, 'bad');
  }
}
