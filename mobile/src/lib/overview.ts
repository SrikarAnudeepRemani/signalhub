// Overview numbers. The server counts the week once (GET /v1/overview); after that, new items from the live
// feed are added here. That is instant, and much cheaper than re-reading a week of items for every new one.
import { useFocusEffect } from 'expo-router';
import { useCallback, useMemo, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { api, errorMessage } from './api';
import { CATEGORIES } from './signals';
import { clock, dayName, plainDate, toDate } from './time';
import type { Bucket, Connection, Item, Meeting, Overview, SignalId } from './types';

const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const sameDay = (a: Date, b: Date) => a.toDateString() === b.toDateString();
const emptyBucket = (start: number): Bucket => ({ start: new Date(start).toISOString(), total: 0, counts: { messaging: 0, email: 0, voice: 0, calendar: 0 } });

function count(buckets: Bucket[], index: number, item: Item) {
  const b = buckets[index];
  if (!b) return;
  buckets[index] = { ...b, total: b.total + 1, counts: { ...b.counts, [item.category]: (b.counts[item.category] ?? 0) + 1 } };
}

export function addLiveItems(base: Overview, items: Item[], now = Date.now()): Overview {
  const since = Date.parse(base.generatedAt);
  const fresh = items.filter((i) => (toDate(i.capturedAt)?.getTime() ?? 0) > since);
  const hours = [...base.hours];
  while (hours.length && now - Date.parse(hours[hours.length - 1].start) >= HOUR) {
    hours.push(emptyBucket(Date.parse(hours[hours.length - 1].start) + HOUR));
    hours.shift();
  }
  const days = [...base.days];
  const today = { total: base.today.total, categories: { ...base.today.categories }, signals: { ...base.today.signals } };
  for (const item of fresh) {
    const at = toDate(item.occurredAt);
    if (!at) continue;
    count(hours, Math.floor((at.getTime() - Date.parse(hours[0].start)) / HOUR), item);
    count(days, days.findIndex((d) => sameDay(new Date(d.start), at)), item);
    if (sameDay(at, new Date(now))) {
      today.total += 1;
      today.categories[item.category] = (today.categories[item.category] ?? 0) + 1;
      today.signals[item.signal] = (today.signals[item.signal] ?? 0) + 1;
    }
  }
  const timed = fresh.find((i) => !i.backfill && i.latencyMs != null);
  const capture = base.capture.typicalMs === null && timed ? { typicalMs: timed.latencyMs ?? null, samples: 1 } : base.capture;
  return { ...base, hours, days, today, capture };
}

export function useOverview(uid: string | undefined, items: Item[]) {
  const [base, setBase] = useState<Overview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const loadedAt = useRef(0);

  const load = useCallback(async () => {
    const before = loadedAt.current;
    loadedAt.current = Date.now();
    try {
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
      setBase(await api<Overview>(`/v1/overview${tz ? `?tz=${encodeURIComponent(tz)}` : ''}`));
      setError(null);
    } catch (e) {
      loadedAt.current = before;
      setError(errorMessage(e));
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      if (!uid) return;
      const refresh = () => {
        const age = Date.now() - loadedAt.current;
        if (age > 30 * 60_000 || !sameDay(new Date(loadedAt.current), new Date())) void load();
      };
      if (Date.now() - loadedAt.current > 5 * 60_000) void load();
      const timer = setInterval(() => AppState.currentState === 'active' && refresh(), 60_000);
      return () => clearInterval(timer);
    }, [uid, load]),
  );

  const data = useMemo(() => (base ? addLiveItems(base, items) : null), [base, items]);
  return { data, error, reload: load };
}

/** Both calendars in one list: finished meetings removed, the same meeting in two calendars shown once. */
export function nextMeetings(connections: Partial<Record<SignalId, Connection>>, limit = 5, now = Date.now()): Meeting[] {
  const found: { at: number; meeting: Meeting }[] = [];
  for (const connection of Object.values(connections)) {
    if (connection?.status !== 'connected') continue;
    for (const m of connection.upcoming ?? []) {
      const at = (m.allDay ? plainDate(m.start) : new Date(m.start)).getTime();
      const end = (m.allDay ? plainDate(m.end) : new Date(m.end)).getTime();
      if (end > now && at < now + 7 * DAY) found.push({ at, meeting: { ...m, signal: connection.signal } });
    }
  }
  found.sort((a, b) => a.at - b.at);
  const unique = new Map<string, Meeting>();
  for (const { meeting } of found) {
    const key = `${meeting.title.trim().toLowerCase()}|${meeting.start}`;
    if (!unique.has(key)) unique.set(key, meeting);
  }
  return [...unique.values()].slice(0, limit);
}

const NOUN = { messaging: ['message', 'messages'], email: ['email', 'emails'], voice: ['call or note', 'calls and notes'], calendar: ['calendar update', 'calendar updates'] };

/** One plain sentence about today, built from the same numbers the page shows. */
export function daySummary(today: Overview['today'], connected: number, meetings: Meeting[], now = new Date()): string {
  if (!connected && !today.total) return 'Connect your first signal to start capturing.';
  const parts = CATEGORIES.flatMap(({ id }) => {
    const n = today.categories[id] ?? 0;
    return n ? [`${n} ${NOUN[id][n === 1 ? 0 : 1]}`] : [];
  });
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts[parts.length - 1]}` : parts[0];
  let text = list ? `Today so far: ${list}.` : `Nothing new yet today. ${connected} ${connected === 1 ? 'signal is' : 'signals are'} listening.`;
  const next = meetings.find((m) => !m.allDay);
  if (next) {
    const at = new Date(next.start);
    const day = dayName(at);
    const when = day === 'Today' ? ` at ${clock(at)}` : `, ${day === 'Tomorrow' ? 'tomorrow' : day} at ${clock(at)}`;
    text += at > now ? ` Next meeting: ${next.title}${when}.` : ` Happening now: ${next.title}.`;
  }
  return text;
}
