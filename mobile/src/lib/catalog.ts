// In simple words: Gets the list of signals from the server. A copy is inside the app, so the first page opens
// without waiting.

// The signals, their groups and the limits all come from the server (GET /v1/catalog), so a new signal shows up
// without a new version of the app. catalog.json is a copy made by the same server code: the first page does not
// have to wait for the network.
import { Platform } from 'react-native';

import type { IconName } from '@/components/icons';

import { api } from './api';
import bundled from './catalog.json';
import { createStore } from './store';
import type { Category, FormField, SignalId } from './types';

export type SetupStep = { title: string; text: string; link?: { label: string; url?: string | null } | null; quote?: string | null };

/** The connect page of a signal that needs more than a sign-in window. */
export type Setup = {
  intro: string;
  question?: string | null;
  choices: { id: string; label: string; step: SetupStep; values: Record<string, string>; placeholders: Record<string, string> }[];
  steps: SetupStep[];
  fields: FormField[];
  elsewhere?: string | null;
};

export type SignalMeta = {
  id: SignalId;
  name: string;
  category: Category;
  provider: string;
  mode: 'push' | 'poll' | 'device';
  connect: 'oauth' | 'form' | 'device';
  description: string;
  /** Set when only the SignalHub app on that kind of phone can connect it. */
  platform: string | null;
  /** What people can add to it from SignalHub. */
  creates: 'event' | null;
  setup: Setup | null;
};

/** One group of signals. `one` and `many` are its words for counting: "1 message", "2 messages". */
export type CategoryMeta = { id: Category; label: string; short: string; icon: IconName; one: string; many: string };

type Data = {
  signals: SignalMeta[];
  categories: CategoryMeta[];
  signInPages: string[];
  webBaseUrl: string;
  retentionDays: number;
  maxUsers: number;
};

const prepare = (data: Data, fromServer: boolean) => ({
  ...data,
  /** False while the app still uses its own copy, which does not know this server's settings. */
  fromServer,
  byId: Object.fromEntries(data.signals.map((s) => [s.id, s])) as Record<SignalId, SignalMeta | undefined>,
  /** The signal captured by the phone this app runs on, if there is one. */
  thisPhone: data.signals.find((s) => s.platform === Platform.OS),
});

const store = createStore(prepare(bundled as unknown as Data, false));
export const useCatalog = store.use;

/** True when this device cannot connect the signal itself. */
export const isElsewhere = (signal: SignalMeta) => !!signal.platform && signal.platform !== Platform.OS;

export async function refreshCatalog() {
  try {
    store.set(prepare(await api<Data>('/v1/catalog', { anonymous: true }), true));
  } catch {
    // no network: the copy in the app stays in use
  }
}
