// In simple words: Shows times in a friendly way, such as '5m ago' or 'Today'.

import type { Timestamp } from 'firebase/firestore';
import { useEffect, useState } from 'react';

/** Live items carry Firestore timestamps, search results carry ISO text. */
export type Moment = Timestamp | Date | string | null | undefined;

export function toDate(value: Moment): Date | null {
  if (!value) return null;
  const date = value instanceof Date ? value : typeof value === 'string' ? new Date(value) : value.toDate?.();
  return date && !Number.isNaN(date.getTime()) ? date : null;
}

export function timeAgo(value: Moment): string {
  const date = toDate(value);
  if (!date) return 'never';
  const s = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000));
  if (s < 10) return 'just now';
  if (s < 60) return `${s}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`;
  return `${Math.floor(s / 86400)}d ago`;
}

export function formatLatency(ms?: number | null): string | null {
  if (ms === null || ms === undefined) return null;
  if (ms < 100) return 'under 0.1 s';
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`;
  return `${Math.round(ms / 60_000)} min`;
}

export const clock = (d: Date) => d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
export const longDate = (d: Date) => d.toLocaleDateString([], { weekday: 'long', month: 'long', day: 'numeric' });

const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();

/** "Today", "Yesterday", "Tomorrow", otherwise "Mon, Dec 14". */
export function dayName(d: Date): string {
  const days = Math.round((midnight(d) - midnight(new Date())) / 86_400_000);
  if (days === 0) return 'Today';
  if (days === -1) return 'Yesterday';
  if (days === 1) return 'Tomorrow';
  return d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
}

/** A plain date such as "2026-12-17" belongs to no time zone, so it is read as a local day. */
export function plainDate(value: string): Date {
  const [y, m, d] = value.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}

export function timeRange(start?: string | null, end?: string | null): string | null {
  if (!start) return null;
  if (start.length <= 10) return `${dayName(plainDate(start))}, all day`;
  const s = toDate(start);
  const e = toDate(end);
  if (!s) return null;
  return `${dayName(s)}, ${clock(s)}${e ? ` – ${clock(e)}` : ''}`;
}

/** Re-renders the caller so "2m ago" stays true. */
export function useNow(everyMs = 20_000): number {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), everyMs);
    return () => clearInterval(timer);
  }, [everyMs]);
  return now;
}
