// In simple words: The connect page that gives the user a key, for example for the Siri shortcut.

import { useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { useAuth } from '@/lib/auth';
import { startConnect } from '@/lib/connect';
import { useConnections } from '@/lib/live';
import { timeAgo, toDate, useNow } from '@/lib/time';
import { useTheme } from '@/theme';

import { CopyRow } from '../CopyRow';
import { Icon } from '../Icon';
import { Button, ErrorText, Txt } from '../ui';

import { Frame, Step, StepBody, useAction, type ConnectProps } from './parts';

/** A signal sent by something the person sets up with a personal key. The last step waits for the first item. */
export function KeyConnect({ meta, setup }: ConnectProps) {
  const { user } = useAuth();
  const { connections } = useConnections(user?.uid);
  const { busy, error, run } = useAction();
  const [openedAt] = useState(() => Date.now());
  const [key, setKey] = useState<string | null>(null);
  useNow();

  const connection = connections[meta.id];
  const connected = connection?.status === 'connected';
  const last = toDate(connection?.lastEventAt);
  const arrived = !!last && last.getTime() > openedAt;
  const createKey = () => run(async () => setKey((await startConnect(meta.id)).device?.token ?? null));

  return (
    <Frame meta={meta} title={`Connect ${meta.name}`} intro={setup.intro}>
      <Step n={1} title="Create your key" done={!!key}>
        {key ? (
          <CopyRow label="Copy it now. It is shown only once" value={key} secret />
        ) : (
          <>
            <Txt v="small" tone="muted">{connected ? `${meta.name} already has a key. A new key switches the old one off.` : 'The key can add items to your feed, and nothing else.'}</Txt>
            <Button small icon="key-round" variant={connected ? 'secondary' : 'primary'} title={connected ? 'Create a new key' : 'Create my key'} onPress={createKey} loading={busy} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
          </>
        )}
        {error ? <View style={{ marginTop: 12 }}><ErrorText>{error}</ErrorText></View> : null}
      </Step>
      {setup.steps.map((step, i) => {
        const final = i === setup.steps.length - 1;
        return (
          <Step key={step.title} n={i + 2} title={step.title} done={final && arrived}>
            <StepBody step={step} locked={!key && !connected} />
            {final ? <Arrival arrived={arrived} connected={connected} last={last} /> : null}
          </Step>
        );
      })}
    </Frame>
  );
}

function Arrival({ arrived, connected, last }: { arrived: boolean; connected: boolean; last: Date | null }) {
  const { c } = useTheme();
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 9, marginTop: 14 }}>
      {arrived ? <Icon name="circle-check" size={17} color={c.good} /> : connected ? <ActivityIndicator size="small" color={c.accent} /> : <Icon name="clock" size={16} color={c.faint} />}
      <Txt v="small" tone={arrived ? 'good' : 'muted'} style={{ flex: 1, fontWeight: arrived ? '600' : '400' }}>
        {arrived ? 'It arrived. You can see it in your feed.' : !connected ? 'Create the key first.' : last ? `Listening. The last item came ${timeAgo(last)}.` : 'Waiting for the first item…'}
      </Txt>
    </View>
  );
}
