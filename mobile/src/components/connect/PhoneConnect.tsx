// In simple words: The connect page for an Android phone. It asks for the phone's permissions and saves the key
// on the phone.

import { useState } from 'react';
import { View } from 'react-native';

import { requestAndroidPermissions, saveAndroidToken, syncCalls } from '@/lib/android';
import { startConnect } from '@/lib/connect';

import { Button, ErrorText, Txt } from '../ui';

import { Frame, Step, StepBody, useAction, useLeave, type ConnectProps } from './parts';

const REFUSED = 'not allowed. You can change this in the phone settings.';

/** A signal captured by the phone this app runs on. The key stays inside the app. */
export function PhoneConnect({ meta, setup }: ConnectProps) {
  const leave = useLeave();
  const { busy, error, run } = useAction();
  const [result, setResult] = useState<{ calls: boolean; mic: boolean; synced: number } | null>(null);

  const connect = () =>
    run(async () => {
      const allowed = await requestAndroidPermissions();
      const start = await startConnect(meta.id);
      if (start.device) await saveAndroidToken(start.device.token);
      setResult({ ...allowed, synced: allowed.calls ? await syncCalls() : 0 });
    });

  return (
    <Frame meta={meta} title="Connect this phone" intro={setup.intro}>
      {setup.steps.map((step, i) => {
        const final = i === setup.steps.length - 1;
        return (
          <Step key={step.title} n={i + 1} title={step.title} done={!!result}>
            <StepBody step={step} />
            {final && error ? <View style={{ marginTop: 12 }}><ErrorText>{error}</ErrorText></View> : null}
            {final && !result ? <Button title="Allow and connect" icon="plug" onPress={connect} loading={busy} style={{ marginTop: 14, alignSelf: 'flex-start' }} /> : null}
          </Step>
        );
      })}
      {result ? (
        <Step n={setup.steps.length + 1} title="Connected" done>
          <Txt v="small" tone="muted">Calls: {result.calls ? `on${result.synced ? `, ${result.synced} recent ${result.synced === 1 ? 'call' : 'calls'} added` : ''}.` : REFUSED}</Txt>
          <Txt v="small" tone="muted">Voice notes: {result.mic ? 'on. Use “Speak a note” on the Feed page.' : REFUSED}</Txt>
          <Button title="Done" variant="secondary" onPress={leave} style={{ marginTop: 14, alignSelf: 'flex-start' }} />
        </Step>
      ) : null}
    </Frame>
  );
}
