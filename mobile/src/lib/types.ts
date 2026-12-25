// In simple words: The shape of the data that the app gets from the server.

import type { Timestamp } from 'firebase/firestore';

/** Both lists live on the server; see catalog.ts. */
export type SignalId = string;
export type Category = string;
export type ConnectionStatus = 'pending' | 'connected' | 'error' | 'disconnected';

/** users/{uid}/connections/{signal} (written by the server, read live by the app) */
export type Connections = Record<SignalId, Connection | undefined>;

export type Connection = {
  signal: SignalId;
  status: ConnectionStatus;
  mode?: 'push' | 'poll' | 'device';
  accountLabel?: string | null;
  connectedAt?: Timestamp | null;
  lastEventAt?: Timestamp | null;
  lastSyncAt?: Timestamp | null;
  itemCount?: number;
  avgLatencyMs?: number | null;
  lastError?: string | null;
  notice?: string | null;
  /** The person allowed SignalHub to add events, not only to read. */
  canCreate?: boolean;
  /** Calendars only: the next meetings, refreshed by the server. */
  upcoming?: Meeting[] | null;
};

/** Timed meetings use UTC ISO text. All-day ones use plain dates, and their end date is exclusive. */
export type Meeting = {
  id: string;
  title: string;
  start: string;
  end: string;
  allDay: boolean;
  location?: string | null;
  joinUrl?: string | null;
  url?: string | null;
  signal?: SignalId;
};

/** POST /v1/events. The times are UTC ISO text, the time zone says how the invitation shows them. */
export type EventDraft = {
  signal: SignalId;
  clientId: string;
  title: string;
  start: string;
  end: string;
  timeZone: string;
  guests: string[];
  location: string;
  notes: string;
  video: boolean;
};

export type Bucket = { start: string; total: number; counts: Record<Category, number> };

/** GET /v1/overview */
export type Overview = {
  generatedAt: string;
  today: { total: number; categories: Record<Category, number>; signals: Record<SignalId, number> };
  capture: { typicalMs: number | null; samples: number };
  hours: Bucket[];
  days: Bucket[];
  capped: boolean;
};

/** Where a message was written. `name` is the channel, or the title of the chat. */
export type Conversation = { type?: 'direct' | 'group' | 'channel' | 'meeting'; name?: string | null };

/** users/{uid}/items/{itemId} */
export type Item = {
  id: string;
  signal: SignalId;
  category: Category;
  kind: 'message' | 'email' | 'event' | 'voice_note' | 'call';
  title: string;
  body: string;
  actor?: { name?: string | null; address?: string | null } | null;
  occurredAt: Timestamp | string;
  capturedAt: Timestamp | string;
  latencyMs?: number | null;
  backfill?: boolean;
  sourceUrl?: string | null;
  metadata?: Record<string, unknown> & { conversation?: Conversation };
};

export type FormField = {
  name: string;
  label: string;
  type: 'text' | 'email' | 'password' | 'number';
  placeholder?: string | null;
  help?: string | null;
  required: boolean;
};

export type ConnectStart = {
  signal: SignalId;
  kind: 'oauth' | 'form' | 'device' | 'done';
  authUrl?: string;
  device?: { token: string; ingestUrl: string };
};
