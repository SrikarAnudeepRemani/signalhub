// How one captured item reads on screen. Connectors store neutral titles ("#launch", "Chat · Ana");
// people read "Priya Sharma in #launch" with the message below it.
import { SIGNAL_BY_ID } from './signals';
import { timeRange } from './time';
import type { Item } from './types';

export const textOf = (value: unknown) => (typeof value === 'string' && value ? value : null);
export const KIND_LABEL: Record<Item['kind'], string> = { message: 'Message', email: 'Email', event: 'Event', voice_note: 'Voice note', call: 'Call' };

export function callLength(item: Item): string | null {
  const s = Number(item.metadata?.durationSeconds ?? 0);
  if (item.kind !== 'call' || !s) return null;
  return s < 60 ? `${s} seconds` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

export function headline(item: Item): string {
  const who = item.actor?.name;
  if (item.kind !== 'message' || !who) return item.title;
  if (item.title.startsWith('DM with') || item.title === 'Direct message' || item.title.startsWith('Chat · ')) return who;
  if (item.title === 'Group DM') return `${who} in a group message`;
  if (item.title.startsWith('Group chat · ')) return `${who} in a group chat`;
  if (item.title.startsWith('Meeting chat · ')) return `${who} in a meeting chat`;
  return `${who} in ${item.title}`;
}

/** The text below the headline. Calendar connectors start the text with the time in UTC, shown separately here. */
export function bodyOf(item: Item): string {
  if (item.kind === 'event') return item.body.split('\n').slice(1).join('\n').trim();
  if (item.kind === 'voice_note' || item.kind === 'call') return item.body === item.title || item.kind === 'call' ? '' : item.body;
  return item.body.trim();
}

/** One line for lists: who it is from, then the start of the text. */
export function preview(item: Item): { lead: string; rest: string } {
  const body = bodyOf(item).replace(/\s+/g, ' ');
  if (item.kind === 'message') return { lead: body || 'No text', rest: '' };
  if (item.kind === 'event') {
    const parts = [timeRange(textOf(item.metadata?.start), textOf(item.metadata?.end)), textOf(item.metadata?.location)];
    return { lead: parts.filter(Boolean).join(' · ') || item.actor?.name || 'Event', rest: '' };
  }
  if (item.kind === 'call') return { lead: callLength(item) ?? 'Not answered', rest: '' };
  if (item.kind === 'voice_note') return { lead: `Spoken on ${textOf(item.metadata?.device) ?? SIGNAL_BY_ID[item.signal]?.name ?? 'your phone'}`, rest: '' };
  return { lead: item.actor?.name || item.actor?.address || '', rest: body };
}

/** Name plus address, when the address means something to people (Slack stores an internal id there). */
export function sender(item: Item): string | null {
  const { name, address } = item.actor ?? {};
  const readable = address && (address.includes('@') || /^\+?[\d\s()-]{4,}$/.test(address)) ? address : null;
  return [name, readable].filter((v, i, all) => v && all.indexOf(v) === i).join(' · ') || null;
}
