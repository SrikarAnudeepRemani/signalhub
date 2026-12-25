// In simple words: The app's calls to connect and disconnect a signal, sync it, or create an event.

import { api } from './api';
import { authReturnUrl, openAuth } from './platform/openAuth';
import type { ConnectStart, EventDraft, SignalId } from './types';

/** OAuth signals: ask the API for a sign-in URL, open it; the status board updates live when done.
 * `create`: also ask for the permission to add events, not only to read. */
export async function connectOAuth(signal: SignalId, create = false): Promise<string> {
  const returnTo = authReturnUrl();
  const start = await api<ConnectStart>(`/v1/connections/${signal}/connect`, { json: { returnTo, create } });
  if (start.kind !== 'oauth' || !start.authUrl) throw new Error('Unexpected connect response');
  return openAuth(start.authUrl, returnTo);
}

export const startConnect = (signal: SignalId) =>
  api<ConnectStart>(`/v1/connections/${signal}/connect`, { json: {} });

export const completeConnect = (signal: SignalId, values: Record<string, string>) =>
  api(`/v1/connections/${signal}/complete`, { json: values });

export const disconnectSignal = (signal: SignalId, purge = false) =>
  api(`/v1/connections/${signal}?purge=${purge}`, { method: 'DELETE' });

export const createEvent = (event: EventDraft) => api('/v1/events', { json: event });

export const syncSignal = (signal: SignalId) => api(`/v1/connections/${signal}/sync`, { method: 'POST' });
