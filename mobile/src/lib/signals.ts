import type { Category, ConnectKind, SignalId } from './types';

export type SignalMeta = {
  id: SignalId;
  name: string;
  category: Category;
  connect: ConnectKind;
  color: string;
  glyph: string;
  blurb: string;
};

// Mirrors backend/app/core/signals.py
export const SIGNALS: SignalMeta[] = [
  { id: 'slack', name: 'Slack', category: 'messaging', connect: 'oauth', color: '#E01E5A', glyph: 'S',
    blurb: 'Channels, private channels & DMs — Events API, real time' },
  { id: 'teams', name: 'Microsoft Teams', category: 'messaging', connect: 'oauth', color: '#6264A7', glyph: 'T',
    blurb: '1:1, group & meeting chats — Microsoft Graph' },
  { id: 'outlook_mail', name: 'Outlook Mail', category: 'email', connect: 'oauth', color: '#0A64AD', glyph: 'O',
    blurb: 'New inbox email — Graph push + delta sync' },
  { id: 'apple_mail', name: 'Apple Mail', category: 'email', connect: 'form', color: '#3B82F6', glyph: '✉',
    blurb: 'iCloud inbox over IMAP (app-specific password)' },
  { id: 'siri', name: 'Apple Siri', category: 'voice', connect: 'device', color: '#A855F7', glyph: '◉',
    blurb: '“Hey Siri, Capture to SignalHub” — voice notes' },
  { id: 'android', name: 'Google Android', category: 'voice', connect: 'device', color: '#22C55E', glyph: 'A',
    blurb: 'Calls (call log) + voice notes from your Android phone' },
  { id: 'google_calendar', name: 'Google Calendar', category: 'calendar', connect: 'oauth', color: '#4285F4', glyph: 'G',
    blurb: 'New & changed events — push channel + sync token' },
  { id: 'outlook_calendar', name: 'Outlook Calendar', category: 'calendar', connect: 'oauth', color: '#0F6CBD', glyph: '31',
    blurb: 'New & changed events — Graph push + delta sync' },
];

export const SIGNAL_BY_ID = Object.fromEntries(SIGNALS.map((s) => [s.id, s])) as Record<SignalId, SignalMeta>;

export const CATEGORIES: { id: Category; label: string; icon: string }[] = [
  { id: 'messaging', label: 'Messaging', icon: '💬' },
  { id: 'email', label: 'Email', icon: '✉️' },
  { id: 'voice', label: 'Phone / Voice', icon: '🎙️' },
  { id: 'calendar', label: 'Calendar', icon: '📅' },
];
