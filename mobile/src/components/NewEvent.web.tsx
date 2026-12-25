// In simple words: The New event button and its form, for the website and Teams.

// The "New event" button and its form. The event goes into the person's own calendar at Google or Microsoft, and
// comes back to SignalHub like every other event.
import { useState, type CSSProperties } from 'react';
import { ScrollView, View } from 'react-native';

import { useCatalog, type SignalMeta } from '@/lib/catalog';
import { connectOAuth, createEvent } from '@/lib/connect';
import { useLayout } from '@/lib/layout';
import type { Connection, Connections, SignalId } from '@/lib/types';
import { notify } from '@/lib/ui';
import { radius, useTheme } from '@/theme';

import { useAction } from './connect/parts';
import { Icon } from './Icon';
import { Sheet } from './Sheet';
import { Button, ErrorText, Field, inputStyle, Segmented, Txt } from './ui';

const HALF_HOUR = 1_800_000;
const LONGEST_NIGHT = 12 * 3_600_000;
const two = (n: number) => String(n).padStart(2, '0');
const dateOf = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const timeOf = (d: Date) => `${two(d.getHours())}:${two(d.getMinutes())}`;
const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3, 5));

function emptyDraft() {
  const start = new Date((Math.floor(Date.now() / HALF_HOUR) + 1) * HALF_HOUR);
  return {
    clientId: `${Date.now()}-${Math.random()}`, // the server sees by this that a form was sent twice
    title: '', date: dateOf(start), from: timeOf(start), to: timeOf(new Date(start.getTime() + HALF_HOUR)),
    guests: '', location: '', notes: '', video: false,
  };
}
type Draft = ReturnType<typeof emptyDraft>;

/** An end before the start is on the next day (23:30 to 00:30). When that makes it very long, it is a mistake. */
function moments({ date, from, to }: Draft) {
  if (!date || !from || !to) throw new Error('Choose a date, a start and an end.');
  const start = new Date(`${date}T${from}`);
  const end = new Date(`${date}T${to}`);
  if (end <= start) {
    end.setDate(end.getDate() + 1);
    if (end.getTime() - start.getTime() > LONGEST_NIGHT) throw new Error('The end has to be after the start.');
  }
  return { start: start.toISOString(), end: end.toISOString() };
}

/** Another start keeps the length. */
function moveStart({ from: old, to }: Draft, from: string): Partial<Draft> {
  if (!from || !old || !to) return { from };
  const end = (minutes(from) + minutes(to) - minutes(old) + 2 * 1440) % 1440;
  return { from, to: `${two(Math.floor(end / 60))}:${two(end % 60)}` };
}

export function NewEvent({ connections }: { connections: Connections }) {
  const { signals } = useCatalog();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<SignalId | null>(null);
  const [draft, setDraft] = useState(emptyDraft); // kept here, so that closing the sheet by accident loses nothing
  const calendars = signals.filter((s) => s.creates === 'event' && ['connected', 'error'].includes(connections[s.id]?.status ?? ''));
  const calendar = calendars.find((s) => s.id === chosen) ?? calendars.find((s) => connections[s.id]?.canCreate) ?? calendars[0];
  const connection = calendar && connections[calendar.id];
  if (!calendar || !connection) return null;

  function onOpen() {
    if (!draft.title) setDraft(emptyDraft()); // the suggested time may be over by now
    setOpen(true);
  }

  function onCreated(guests: number) {
    setOpen(false);
    setDraft(emptyDraft());
    notify('Event created', `It is in your ${calendar.name}${guests ? ', and the invitations are on their way' : ''}.`, 'good');
  }

  return (
    <>
      <Button small variant="secondary" icon="plus" title="New event" onPress={onOpen} />
      <Sheet open={open} closeLabel="Close new event" onClose={() => setOpen(false)}>
        <ScrollView contentContainerStyle={{ padding: 22 }} keyboardShouldPersistTaps="handled">
          <Txt v="title" accessibilityRole="header" style={{ fontSize: 20, lineHeight: 27, marginBottom: 18 }}>New event</Txt>
          {calendars.length > 1 ? (
            <View style={{ marginBottom: 18 }}>
              <Segmented stretch options={calendars.map((s) => ({ id: s.id, label: s.name }))} value={calendar.id} onChange={setChosen} />
            </View>
          ) : null}
          {connection.status === 'connected' && connection.canCreate ? (
            <EventForm calendar={calendar} draft={draft} onChange={(change) => setDraft((d) => ({ ...d, ...change }))} onCreated={onCreated} />
          ) : (
            <Permission key={calendar.id} calendar={calendar} connection={connection} />
          )}
        </ScrollView>
      </Sheet>
    </>
  );
}

/** Until now SignalHub may only read. When the person allows more in the other window, the live connection shows the form. */
function Permission({ calendar, connection }: { calendar: SignalMeta; connection: Connection }) {
  const { busy, error, run } = useAction();
  const signedInAt = connection.connectedAt?.toMillis() ?? 0;
  const [before, setBefore] = useState<number | null>(null);
  const expired = connection.status === 'error';
  const refused = !expired && before !== null && before !== signedInAt; // signed in again, but still not allowed

  const ask = () =>
    run(async () => {
      setBefore(signedInAt);
      await connectOAuth(calendar.id, true);
    });

  return (
    <View>
      <Txt>
        {expired
          ? `${calendar.name} needs you to sign in again.`
          : `SignalHub can only read your ${calendar.name} so far. To create events, it needs your permission once.`}
      </Txt>
      <Txt v="small" tone="muted" style={{ marginTop: 8, marginBottom: 18 }}>
        {calendar.provider} opens its own page. Choose {connection.accountLabel ?? 'the same account'}. If the page shows boxes, tick all of them.
      </Txt>
      <ErrorText>{error ?? (refused ? 'The permission was not given. Press the button again and tick all boxes on the page.' : null)}</ErrorText>
      <Button icon="shield-check" title={expired ? 'Sign in again' : 'Allow SignalHub to create events'} loading={busy} onPress={ask} />
    </View>
  );
}

function EventForm({ calendar, draft, onChange, onCreated }: { calendar: SignalMeta; draft: Draft; onChange: (change: Partial<Draft>) => void; onCreated: (guests: number) => void }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  const { busy, error, run } = useAction();
  const guests = [...new Set(draft.guests.split(/[\s,;]+/).filter(Boolean))];

  const create = () =>
    run(async () => {
      const { clientId, title, location, notes, video } = draft;
      const timeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
      await createEvent({ signal: calendar.id, clientId, title, location, notes, video, guests, timeZone, ...moments(draft) });
      onCreated(guests.length);
    });

  return (
    <View>
      <Field label="Title" value={draft.title} onChangeText={(title) => onChange({ title })} placeholder="Project sync" autoCorrect maxLength={250} autoFocus={!phone} />
      <BrowserField label="Date" type="date" value={draft.date} min={dateOf(new Date())} onChange={(date) => onChange({ date })} />
      <View style={{ flexDirection: 'row', gap: 12 }}>
        <BrowserField label="Start" type="time" value={draft.from} onChange={(from) => onChange(moveStart(draft, from))} />
        <BrowserField label="End" type="time" value={draft.to} onChange={(to) => onChange({ to })} help={draft.to && draft.to < draft.from ? 'On the next day' : undefined} />
      </View>
      <Field label="Guests (optional)" value={draft.guests} onChangeText={(text) => onChange({ guests: text })} placeholder="name@company.com, name@company.com" autoCapitalize="none" keyboardType="email-address" />
      <Field label="Place (optional)" value={draft.location} onChangeText={(location) => onChange({ location })} placeholder="Room or address" maxLength={500} />
      <Field label="Notes (optional)" value={draft.notes} onChangeText={(notes) => onChange({ notes })} autoCorrect multiline rows={3} maxLength={8000} />
      <Txt v="strong" style={{ marginBottom: 6 }}>Video call link</Txt>
      <View style={{ marginBottom: 20 }}>
        <Segmented options={[{ id: 'no', label: 'No' }, { id: 'yes', label: 'Yes', icon: 'video' }]} value={draft.video ? 'yes' : 'no'} onChange={(v) => onChange({ video: v === 'yes' })} />
      </View>
      {guests.length ? (
        <View style={{ flexDirection: 'row', gap: 8, backgroundColor: c.accentSoft, borderRadius: radius.md, padding: 12, marginBottom: 14 }}>
          <View style={{ paddingTop: 2 }}><Icon name="mail" size={16} color={c.accent} /></View>
          <Txt v="small" style={{ flex: 1 }}>
            When you press Create, {calendar.name} sends an invitation by email to {guests.length === 1 ? guests[0] : `${guests.length} guests`}.
          </Txt>
        </View>
      ) : null}
      <ErrorText>{error}</ErrorText>
      <Button title="Create" loading={busy} onPress={create} />
    </View>
  );
}

/** The browser's own picker, made to look like `Field`. */
function BrowserField({ label, type, value, min, help, onChange }: { label: string; type: 'date' | 'time'; value: string; min?: string; help?: string; onChange: (value: string) => void }) {
  const { c } = useTheme();
  const [focused, setFocused] = useState(false);
  const { paddingHorizontal, paddingVertical, ...look } = inputStyle(c, focused);
  return (
    <View style={{ flex: 1, minWidth: 0, marginBottom: 16 }}>
      <Txt v="strong" style={{ marginBottom: 6 }}>{label}</Txt>
      <input
        type={type}
        aria-label={label}
        value={value}
        min={min}
        onChange={(e) => onChange(e.target.value)}
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        // Without `appearance: none`, iPhones make these fields wider than the space they have
        style={{ ...(look as CSSProperties), appearance: 'none', boxSizing: 'border-box', width: '100%', minWidth: 0, borderStyle: 'solid', padding: `${paddingVertical}px ${paddingHorizontal}px`, textAlign: 'left' }}
      />
      {help ? <Txt v="small" tone="faint" style={{ marginTop: 6 }}>{help}</Txt> : null}
    </View>
  );
}
