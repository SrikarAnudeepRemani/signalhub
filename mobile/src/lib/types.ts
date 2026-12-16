import type { Timestamp } from 'firebase/firestore';

export type SignalId =
  | 'slack'
  | 'teams'
  | 'outlook_mail'
  | 'apple_mail'
  | 'siri'
  | 'android'
  | 'google_calendar'
  | 'outlook_calendar';

export type Category = 'messaging' | 'email' | 'voice' | 'calendar';
export type ConnectKind = 'oauth' | 'form' | 'device';
export type ConnectionStatus = 'pending' | 'connected' | 'error' | 'disconnected';

/** users/{uid}/connections/{signal} (written by the backend, read live by the app) */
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
  /** Calendars only: the next meetings, refreshed by the backend. */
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

export type Bucket = { start: string; total: number; counts: Record<Category, number> };

/** GET /v1/overview */
export type Overview = {
  generatedAt: string;
  today: { total: number; categories: Partial<Record<Category, number>>; signals: Partial<Record<SignalId, number>> };
  capture: { typicalMs: number | null; samples: number };
  hours: Bucket[];
  days: Bucket[];
  capped: boolean;
};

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
  metadata?: Record<string, unknown>;
};

export type FormField = {
  name: string;
  label: string;
  type: 'text' | 'email' | 'password' | 'number';
  placeholder?: string;
  help?: string;
  required: boolean;
  default?: string;
};

export type ConnectStart = {
  signal: SignalId;
  kind: 'oauth' | 'form' | 'device' | 'done';
  authUrl?: string;
  fields?: FormField[];
  device?: {
    token: string;
    ingestUrl: string;
    shortcutUrl?: string | null;
    phrase?: string;
    steps: string[];
    request?: unknown;
  };
  message?: string;
};
