import type { Connections } from '@/lib/types';

// Only the website and the Teams tab create events: the form uses the browser's own date and time fields.
export function NewEvent(_: { connections: Connections }) {
  return null;
}
