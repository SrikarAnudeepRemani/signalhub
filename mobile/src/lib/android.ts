// In simple words: Sends calls and voice notes from an Android phone to our server. When a call ends, the phone
// tells us and we send it.

// What the app itself captures on an Android phone: the call log (native module) and voice notes. They are sent to
// /v1/ingest/device with a key that already belongs to one signal, so no signal is named here.
import { AppState, PermissionsAndroid, Platform } from 'react-native';

import type { CallEntry } from '../../modules/call-log/src/CallLog.types';
import CallLog from '../../modules/call-log/src/CallLogModule';
import { config } from './config';
import { deviceStore } from './deviceStore';

const TOKEN_KEY = 'signalhub.android.token';
const LAST_KEY = 'signalhub.android.lastCallMs';
const DIRECTION: Record<number, string> = { 1: 'incoming', 2: 'outgoing', 3: 'missed', 5: 'rejected', 6: 'rejected' };

export const isAndroid = Platform.OS === 'android';
export const callLogAvailable = isAndroid && !!CallLog;

export const saveAndroidToken = (token: string) => deviceStore.set(TOKEN_KEY, token);
export const getAndroidToken = () => deviceStore.get(TOKEN_KEY);
export async function clearAndroidToken() {
  await deviceStore.del(TOKEN_KEY);
  await deviceStore.del(LAST_KEY);
}

async function ingest(token: string, payload: Record<string, unknown>) {
  const res = await fetch(`${config.apiBaseUrl}/v1/ingest/device`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error(`Ingest failed (${res.status})`);
}

export async function requestAndroidPermissions(): Promise<{ calls: boolean; mic: boolean }> {
  if (!isAndroid) return { calls: false, mic: false };
  const res = await PermissionsAndroid.requestMultiple([
    PermissionsAndroid.PERMISSIONS.READ_CALL_LOG,
    PermissionsAndroid.PERMISSIONS.RECORD_AUDIO,
  ]);
  return {
    calls: res[PermissionsAndroid.PERMISSIONS.READ_CALL_LOG] === PermissionsAndroid.RESULTS.GRANTED,
    mic: res[PermissionsAndroid.PERMISSIONS.RECORD_AUDIO] === PermissionsAndroid.RESULTS.GRANTED,
  };
}

async function doSyncCalls(): Promise<number> {
  if (!CallLog || !CallLog.hasPermission()) return 0;
  const token = await getAndroidToken();
  if (!token) return 0;
  const since = Number((await deviceStore.get(LAST_KEY)) ?? Date.now() - 6 * 3600_000);
  const calls: CallEntry[] = await CallLog.getCallsSince(since, 50);
  let newest = since;
  for (const c of [...calls].reverse()) {
    await ingest(token, {
      kind: 'call',
      clientId: `call:${c.id}:${c.date}`,
      occurredAt: new Date(c.date).toISOString(),
      device: 'Android phone',
      call: { number: c.number, name: c.name, direction: DIRECTION[c.type] ?? 'unknown', durationSeconds: c.duration },
    });
    newest = Math.max(newest, c.date);
  }
  await deviceStore.set(LAST_KEY, String(newest));
  return calls.length;
}

let inflight: Promise<number> | null = null;
export function syncCalls(): Promise<number> {
  inflight ??= doSyncCalls().finally(() => {
    inflight = null;
  });
  return inflight;
}

/** Near-real-time: the native ContentObserver fires when a call ends; also sync when the app resumes. */
export function startCallCapture(): () => void {
  if (!CallLog) return () => {};
  let timer: ReturnType<typeof setTimeout> | null = null;
  const schedule = () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(() => void syncCalls().catch((e) => console.warn('call sync', e)), 1500);
  };
  const changeSub = CallLog.addListener('onCallLogChanged', schedule);
  const appSub = AppState.addEventListener('change', (s) => s === 'active' && schedule());
  schedule();
  return () => {
    changeSub.remove();
    appSub.remove();
    if (timer) clearTimeout(timer);
  };
}

export async function sendVoiceNote(text: string) {
  const token = await getAndroidToken();
  if (!token) throw new Error('Connect this phone on the Signals page first');
  await ingest(token, {
    kind: 'voice_note',
    text,
    clientId: `voice:${Date.now()}`,
    occurredAt: new Date().toISOString(),
    device: 'Android phone',
  });
}
