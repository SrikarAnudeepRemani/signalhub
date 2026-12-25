// In simple words: The phone app does not create events, so this version shows nothing. The website version is
// in NewEvent.web.tsx.

import type { Connections } from '@/lib/types';

// Only the website and the Teams tab create events: the form uses the browser's own date and time fields.
export function NewEvent(_: { connections: Connections }) {
  return null;
}
