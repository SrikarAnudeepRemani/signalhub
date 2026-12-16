// Questions and short messages shown by the app itself (components/Overlays.tsx). The browser's own
// pop-ups are not used because Microsoft Teams can block them inside a tab.
import { Linking, Platform } from 'react-native';

export type ToastTone = 'info' | 'good' | 'bad';
export type Dialog = { title: string; message: string; ok: string; destructive: boolean; answer: (ok: boolean) => void };
export type Toast = { id: number; title: string; message?: string; tone: ToastTone };
type Overlays = { dialog: Dialog | null; toasts: Toast[] };

let state: Overlays = { dialog: null, toasts: [] };
const listeners = new Set<() => void>();
let lastId = 0;

function update(next: Partial<Overlays>) {
  state = { ...state, ...next };
  listeners.forEach((listener) => listener());
}

export const overlayStore = {
  get: () => state,
  subscribe(listener: () => void) {
    listeners.add(listener);
    return () => {
      listeners.delete(listener);
    };
  },
};

export function confirmAction(title: string, message: string, ok = 'OK', destructive = false): Promise<boolean> {
  state.dialog?.answer(false);
  return new Promise((resolve) => {
    const answer = (value: boolean) => {
      update({ dialog: null });
      resolve(value);
    };
    update({ dialog: { title, message, ok, destructive, answer } });
  });
}

export function dismissToast(id: number) {
  update({ toasts: state.toasts.filter((t) => t.id !== id) });
}

export function notify(title: string, message?: string, tone: ToastTone = 'info') {
  const id = ++lastId;
  update({ toasts: [...state.toasts.slice(-2), { id, title, message, tone }] });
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
