// In simple words: Calls our server. It adds the user's login token to each request and turns errors into clear
// messages.

import { config } from './config';
import { auth } from './firebase';

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public code?: string,
  ) {
    super(message);
  }
}

type Options = { method?: string; json?: unknown; token?: string | null; anonymous?: boolean };

/** Typed fetch against the SignalHub API. Sends the Firebase ID token unless anonymous. */
export async function api<T = unknown>(path: string, opts: Options = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (opts.json !== undefined) headers['Content-Type'] = 'application/json';
  const token = opts.token !== undefined ? opts.token : opts.anonymous ? null : await auth.currentUser?.getIdToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  let res: Response;
  try {
    res = await fetch(`${config.apiBaseUrl}${path}`, {
      method: opts.method ?? (opts.json !== undefined ? 'POST' : 'GET'),
      headers,
      body: opts.json !== undefined ? JSON.stringify(opts.json) : undefined,
    });
  } catch {
    throw new ApiError(0, 'Network error — is the SignalHub API reachable?');
  }
  const text = await res.text();
  let body: any = null;
  try {
    body = text ? JSON.parse(text) : null;
  } catch {
    body = { raw: text };
  }
  if (!res.ok) {
    const detail = Array.isArray(body?.detail) ? body.detail.map((d: any) => d.msg).join(', ') : body?.detail;
    throw new ApiError(res.status, body?.error?.message ?? detail ?? `Request failed (${res.status})`, body?.error?.code);
  }
  return body as T;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof Error) return e.message.replace('Firebase: ', '');
  return String(e);
}
