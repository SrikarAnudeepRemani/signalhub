// Signals that need more than a sign-in window: the Apple Mail mailbox, the Siri shortcut and the Android phone.
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState, type ReactNode } from 'react';
import { ActivityIndicator, ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { CopyRow } from '@/components/CopyRow';
import { Icon } from '@/components/Icon';
import { SignalLogo } from '@/components/SignalLogo';
import { Button, Card, ErrorText, Field, IconButton, Segmented, Txt } from '@/components/ui';
import { isAndroid, requestAndroidPermissions, saveAndroidToken, syncCalls } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { completeConnect, startConnect } from '@/lib/connect';
import { useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { SIGNAL_BY_ID, type SignalMeta } from '@/lib/signals';
import { timeAgo, toDate, useNow } from '@/lib/time';
import type { ConnectStart, SignalId } from '@/lib/types';
import { notify, openUrl } from '@/lib/ui';
import { useTheme } from '@/theme';

export default function ConnectScreen() {
  const { signal } = useLocalSearchParams<{ signal: string }>();
  const { user, loading } = useAuth();
  const meta = SIGNAL_BY_ID[signal as SignalId];
  if (loading) return null;
  if (!user) return <Frame title="Sign in first" intro="Open SignalHub and sign in, then connect this signal from the Signals page." />;
  if (!meta) return <Frame title="Unknown signal" intro="Go back and choose a signal from the list." />;
  if (meta.id === 'apple_mail') return <MailboxConnect meta={meta} />;
  if (meta.id === 'siri') return <SiriConnect meta={meta} />;
  if (meta.id === 'android') return <AndroidConnect meta={meta} />;
  return <Frame meta={meta} title={`Connect ${meta.name}`} intro="Use the Connect button on the Signals page. It opens the sign-in window." />;
}

function Frame({ meta, title, intro, children }: { meta?: SignalMeta; title: string; intro: string; children?: ReactNode }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const leave = () => (router.canGoBack() ? router.back() : router.replace('/signals'));
  return (
    <ScrollView
      style={{ flex: 1, backgroundColor: c.bg }}
      keyboardShouldPersistTaps="handled"
      contentContainerStyle={{ width: '100%', maxWidth: 640, alignSelf: 'center', padding: phone ? 16 : 32, paddingTop: (phone ? 14 : 40) + insets.top, paddingBottom: 40 + insets.bottom }}
    >
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6, marginLeft: -8, marginBottom: 16 }}>
        <IconButton icon="arrow-left" label="Back to signals" onPress={leave} />
        <Txt v="small" tone="muted">Signals</Txt>
      </View>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 14, marginBottom: 22 }}>
        {meta ? <SignalLogo signal={meta.id} size={52} /> : null}
        <View style={{ flex: 1 }}>
          <Txt v="title" accessibilityRole="header">{title}</Txt>
          <Txt tone="muted" style={{ marginTop: 3 }}>{intro}</Txt>
        </View>
      </View>
      {children}
    </ScrollView>
  );
}

function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: ReactNode }) {
  const { c } = useTheme();
  return (
    <Card style={{ flexDirection: 'row', gap: 14, marginBottom: 12 }}>
      <View style={{ width: 28, height: 28, borderRadius: 14, alignItems: 'center', justifyContent: 'center', backgroundColor: done ? c.goodSoft : c.sunken }}>
        {done ? <Icon name="check" size={15} color={c.good} stroke={2.6} /> : <Txt v="small" style={{ fontWeight: '700' }}>{n}</Txt>}
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt v="heading" style={{ marginTop: 3, marginBottom: 8 }}>{title}</Txt>
        {children}
      </View>
    </Card>
  );
}

type Mailbox = 'icloud' | 'gmail' | 'other';
const MAILBOX: Record<Mailbox, { host: string; email: string; password: string; help: string; link?: [string, string] }> = {
  icloud: {
    host: 'imap.mail.me.com', email: 'you@icloud.com', password: 'xxxx-xxxx-xxxx-xxxx', link: ['Open Apple Account', 'https://account.apple.com/account/manage'],
    help: 'Go to Sign-In and Security, then App-Specific Passwords, and add one called SignalHub. Apple shows it once.',
  },
  gmail: {
    host: 'imap.gmail.com', email: 'you@gmail.com', password: 'xxxx xxxx xxxx xxxx', link: ['Open Google app passwords', 'https://myaccount.google.com/apppasswords'],
    help: 'Create one called SignalHub. Google offers this only when 2-Step Verification is on for your account.',
  },
  other: { host: '', email: 'you@company.com', password: 'App password', help: 'Create an app password in your mail provider’s security settings. Your normal password may not work.' },
};

function MailboxConnect({ meta }: { meta: SignalMeta }) {
  const router = useRouter();
  const [mailbox, setMailbox] = useState<Mailbox>('icloud');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [host, setHost] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const info = MAILBOX[mailbox];

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await completeConnect('apple_mail', { email: email.trim(), appPassword: password, host: mailbox === 'other' ? host.trim() : info.host });
      notify(`${meta.name} is connected`, 'New emails appear in your feed within a minute.', 'good');
      if (router.canGoBack()) router.back();
      else router.replace('/signals');
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Frame meta={meta} title="Connect Apple Mail" intro="Apple has no sign-in for mail, so SignalHub uses an app password. It can be removed at any time.">
      <Step n={1} title="Which mailbox do you use in Apple Mail?">
        <Segmented<Mailbox>
          stretch
          value={mailbox}
          onChange={(m) => {
            setMailbox(m);
            setError(null);
          }}
          options={[{ id: 'icloud', label: 'iCloud' }, { id: 'gmail', label: 'Gmail' }, { id: 'other', label: 'Other' }]}
        />
      </Step>
      <Step n={2} title="Create an app password">
        <Txt v="small" tone="muted">{info.help}</Txt>
        {info.link ? <Button small variant="secondary" icon="arrow-up-right" title={info.link[0]} onPress={() => openUrl(info.link![1])} style={{ marginTop: 12, alignSelf: 'flex-start' }} /> : null}
      </Step>
      <Step n={3} title="Enter it here">
        <Field label="Email address" value={email} onChangeText={setEmail} placeholder={info.email} autoCapitalize="none" autoComplete="off" keyboardType="email-address" />
        <Field label="App password" value={password} onChangeText={setPassword} placeholder={info.password} secureTextEntry autoCapitalize="none" autoComplete="new-password" onSubmitEditing={() => email && password && submit()} />
        {mailbox === 'other' ? <Field label="IMAP server" value={host} onChangeText={setHost} placeholder="imap.company.com" autoCapitalize="none" autoComplete="off" help="Your mail provider lists it in its help pages." /> : null}
        <ErrorText>{error}</ErrorText>
        <Button title="Test and connect" onPress={submit} loading={busy} disabled={!email || !password || (mailbox === 'other' && !host)} style={{ alignSelf: 'flex-start' }} />
      </Step>
    </Frame>
  );
}

function SiriConnect({ meta }: { meta: SignalMeta }) {
  const { c } = useTheme();
  const { user } = useAuth();
  const { connections } = useConnections(user?.uid);
  const [openedAt] = useState(() => Date.now());
  const [device, setDevice] = useState<ConnectStart['device'] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useNow();

  const siri = connections.siri;
  const connected = siri?.status === 'connected';
  const last = toDate(siri?.lastEventAt);
  const arrived = !!last && last.getTime() > openedAt;

  async function createKey() {
    setBusy(true);
    setError(null);
    try {
      setDevice((await startConnect('siri')).device ?? null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Frame meta={meta} title="Connect Apple Siri" intro="Apple does not let apps read what you ask Siri. A shortcut sends the notes you choose to speak.">
      <Step n={1} title="Create your key" done={!!device}>
        {device ? (
          <CopyRow label="Copy it now. It is shown only once" value={device.token} secret />
        ) : (
          <>
            <Txt v="small" tone="muted">{connected ? 'Siri already has a key. A new key switches the old one off.' : 'The key lets your shortcut add notes to your feed, and nothing else.'}</Txt>
            <Button small icon="key-round" variant={connected ? 'secondary' : 'primary'} title={connected ? 'Create a new key' : 'Create my key'} onPress={createKey} loading={busy} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
          </>
        )}
        {error ? <View style={{ marginTop: 12 }}><ErrorText>{error}</ErrorText></View> : null}
      </Step>
      <Step n={2} title="Add the shortcut on your iPhone or Mac">
        <Txt v="small" tone="muted">Open the file, choose “Add Shortcut”, and paste the key when it asks. With the same Apple account on both devices, adding it once is enough.</Txt>
        {device?.shortcutUrl ? (
          <Button small icon="download" title="Get the shortcut" onPress={() => openUrl(device.shortcutUrl)} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
        ) : (
          <Txt v="small" tone="faint" style={{ marginTop: 10 }}>{device ? 'The shortcut link is not set up on this server.' : 'The link appears after you create the key.'}</Txt>
        )}
      </Step>
      <Step n={3} title="Say your first note" done={arrived}>
        <View style={{ backgroundColor: c.sunken, borderRadius: 10, padding: 12 }}>
          <Txt v="strong">“{device?.phrase ?? 'Hey Siri, Capture to SignalHub'}”</Txt>
          <Txt v="small" tone="muted" style={{ marginTop: 2 }}>Wait for Siri to listen, then say the note.</Txt>
        </View>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 9, marginTop: 14 }}>
          {arrived ? <Icon name="circle-check" size={17} color={c.good} /> : connected ? <ActivityIndicator size="small" color={c.accent} /> : <Icon name="clock" size={16} color={c.faint} />}
          <Txt v="small" tone={arrived ? 'good' : 'muted'} style={{ flex: 1, fontWeight: arrived ? '600' : '400' }}>
            {arrived ? 'Your note arrived. It is in your feed.' : !connected ? 'Create the key first.' : last ? `Listening. Last note ${timeAgo(last)}.` : 'Waiting for your first note…'}
          </Txt>
        </View>
      </Step>
    </Frame>
  );
}

function AndroidConnect({ meta }: { meta: SignalMeta }) {
  const router = useRouter();
  const [state, setState] = useState<'idle' | 'working' | 'done'>('idle');
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<{ calls: boolean; mic: boolean; synced: number } | null>(null);

  async function run() {
    setState('working');
    setError(null);
    try {
      const allowed = await requestAndroidPermissions();
      const start = await startConnect('android');
      if (start.device?.token) await saveAndroidToken(start.device.token);
      setResult({ ...allowed, synced: allowed.calls ? await syncCalls() : 0 });
      setState('done');
    } catch (e) {
      setError(errorMessage(e));
      setState('idle');
    }
  }

  if (!isAndroid) {
    return <Frame meta={meta} title="Connect Google Android" intro="Android shares calls only with an app on the phone. Open SignalHub on your Android phone and connect it there." />;
  }
  return (
    <Frame meta={meta} title="Connect this phone" intro="SignalHub captures calls within seconds after they end, and the notes you speak in the app.">
      <Step n={1} title="Allow calls and the microphone" done={state === 'done'}>
        <Txt v="small" tone="muted">Android asks you twice. SignalHub reads who called, when, and for how long. It never records a call.</Txt>
        {error ? <View style={{ marginTop: 12 }}><ErrorText>{error}</ErrorText></View> : null}
        {state === 'done' ? null : <Button title="Allow and connect" icon="plug" onPress={run} loading={state === 'working'} style={{ marginTop: 14, alignSelf: 'flex-start' }} />}
      </Step>
      {result ? (
        <Step n={2} title="Connected" done>
          <Txt v="small" tone="muted">{result.calls ? `Calls: on${result.synced ? `, ${result.synced} recent ${result.synced === 1 ? 'call' : 'calls'} added` : ''}.` : 'Calls: not allowed. You can change this in the phone settings.'}</Txt>
          <Txt v="small" tone="muted">{result.mic ? 'Voice notes: on. Use “Speak a note” on the Feed page.' : 'Voice notes: not allowed. You can change this in the phone settings.'}</Txt>
          <Button title="Done" variant="secondary" onPress={() => router.back()} style={{ marginTop: 14, alignSelf: 'flex-start' }} />
        </Step>
      ) : null}
    </Frame>
  );
}
