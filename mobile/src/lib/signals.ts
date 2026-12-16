import type { IconName } from '@/components/icons';

import type { Category, Connection, ConnectKind, SignalId } from './types';

export type SignalMeta = { id: SignalId; name: string; category: Category; connect: ConnectKind; blurb: string };

// Mirrors backend/app/core/signals.py
export const SIGNALS: SignalMeta[] = [
  { id: 'slack', name: 'Slack', category: 'messaging', connect: 'oauth', blurb: 'Channels, private channels and direct messages' },
  { id: 'teams', name: 'Microsoft Teams', category: 'messaging', connect: 'oauth', blurb: 'One-to-one, group and meeting chats' },
  { id: 'outlook_mail', name: 'Outlook Mail', category: 'email', connect: 'oauth', blurb: 'New email in your Outlook inbox' },
  { id: 'apple_mail', name: 'Apple Mail', category: 'email', connect: 'form', blurb: 'New email in iCloud, Gmail or another inbox' },
  { id: 'siri', name: 'Apple Siri', category: 'voice', connect: 'device', blurb: 'Notes you speak to Siri on iPhone or Mac' },
  { id: 'android', name: 'Google Android', category: 'voice', connect: 'device', blurb: 'Phone calls and voice notes from your phone' },
  { id: 'google_calendar', name: 'Google Calendar', category: 'calendar', connect: 'oauth', blurb: 'New and changed events, and your next meetings' },
  { id: 'outlook_calendar', name: 'Outlook Calendar', category: 'calendar', connect: 'oauth', blurb: 'New and changed events, and your next meetings' },
];

export const SIGNAL_BY_ID = Object.fromEntries(SIGNALS.map((s) => [s.id, s])) as Record<SignalId, SignalMeta>;

export const CATEGORIES: { id: Category; label: string; icon: IconName }[] = [
  { id: 'messaging', label: 'Messages', icon: 'message-square' },
  { id: 'email', label: 'Email', icon: 'mail' },
  { id: 'voice', label: 'Calls and notes', icon: 'mic' },
  { id: 'calendar', label: 'Calendar', icon: 'calendar' },
];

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
