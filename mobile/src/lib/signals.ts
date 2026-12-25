// In simple words: Gives the status text and colour of a connection, the same on every page.

import type { Connection } from './types';

/** One wording and one colour for a connection's state, used on every page. */
export function statusOf(connection?: Connection): { label: string; tone: 'good' | 'warn' | 'bad' | 'idle' } {
  switch (connection?.status) {
    case 'connected':
      return connection.lastError ? { label: 'Needs attention', tone: 'bad' } : { label: 'Connected', tone: 'good' };
    case 'error':
      return { label: 'Needs attention', tone: 'bad' };
    case 'pending':
      return { label: 'Setup not finished', tone: 'warn' };
    default:
      return { label: 'Not connected', tone: 'idle' };
  }
}

/** How items arrive, with the usual delay once there is one to report. */
export function captureMode(connection: Connection | undefined, speed: string | null): string {
  const how = connection?.mode === 'poll' ? 'Checked every minute' : connection?.mode === 'device' ? 'Sent by your device' : 'Live';
  return speed && connection?.mode !== 'poll' ? `Live, usually in ${speed}` : how;
}
