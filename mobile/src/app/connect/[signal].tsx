import * as Clipboard from 'expo-clipboard';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Platform, Text, View } from 'react-native';

import { Button, Card, ErrorText, Field, H1, Muted, Screen } from '@/components/ui';
import { isAndroid, requestAndroidPermissions, saveAndroidToken, syncCalls } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { completeConnect, startConnect } from '@/lib/connect';
import { SIGNAL_BY_ID, type SignalMeta } from '@/lib/signals';
import type { ConnectStart, SignalId } from '@/lib/types';
import { notify, openUrl } from '@/lib/ui';
import { colors } from '@/theme';

export default function ConnectScreen() {
  const { signal } = useLocalSearchParams<{ signal: string }>();
  const meta = SIGNAL_BY_ID[signal as SignalId];
  if (!meta) return <Screen><Muted>Unknown signal.</Muted></Screen>;
  if (meta.connect === 'form') return <FormConnect meta={meta} />;
  if (meta.id === 'siri') return <SiriConnect />;
  if (meta.id === 'android') return <AndroidConnect />;
  return <Screen><Muted>{meta.name} connects with a sign-in link from the Signals tab.</Muted></Screen>;
}

function FormConnect({ meta }: { meta: SignalMeta }) {
  const router = useRouter();
  const [start, setStart] = useState<ConnectStart | null>(null);
  const [values, setValues] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    startConnect(meta.id)
      .then((s) => {
        setStart(s);
        setValues(Object.fromEntries((s.fields ?? []).map((f) => [f.name, f.default ?? ''])));
      })
      .catch((e) => setError(errorMessage(e)));
  }, [meta.id]);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await completeConnect(meta.id, values);
      notify(`${meta.name} connected`, 'New emails appear in your feed within a minute.');
      router.back();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen>
      <H1>Connect {meta.name}</H1>
      {start?.message ? <Muted>{start.message}</Muted> : null}
      <View style={{ height: 16 }} />
      {!start && !error ? <ActivityIndicator color={colors.accent} /> : null}
      {(start?.fields ?? []).map((f) => (
        <Field
          key={f.name}
          label={f.label}
          help={f.help}
          placeholder={f.placeholder}
          value={values[f.name] ?? ''}
          onChangeText={(v) => setValues((old) => ({ ...old, [f.name]: v }))}
          secureTextEntry={f.type === 'password'}
          autoCapitalize="none"
          autoComplete={Platform.OS === 'web' && f.type === 'password' ? 'new-password' : 'off'}
          keyboardType={f.type === 'email' ? 'email-address' : 'default'}
        />
      ))}
      <ErrorText>{error}</ErrorText>
      {start ? <Button title="Test & connect" onPress={submit} loading={busy} style={{ marginTop: 8 }} /> : null}
      {meta.id === 'apple_mail' ? (
        <Button variant="ghost" title="How do I create an app-specific password?" onPress={() => openUrl('https://support.apple.com/en-us/102654')} />
      ) : null}
    </Screen>
  );
}

function SiriConnect() {
  const [start, setStart] = useState<ConnectStart | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    startConnect('siri').then(setStart).catch((e) => setError(errorMessage(e)));
  }, []);
  const d = start?.device;

  return (
    <Screen>
      <H1>Apple Siri</H1>
      <Muted>
        Apple does not let apps read Siri history, so SignalHub captures what you tell Siri through an Apple Shortcut. Say “Hey
        Siri, Capture to SignalHub” on your iPhone or Mac and speak your note — it lands in your feed in about a second.
      </Muted>
      <ErrorText>{error}</ErrorText>
      {!d && !error ? <ActivityIndicator color={colors.accent} style={{ marginTop: 20 }} /> : null}
      {d ? (
        <>
          <Card style={{ marginTop: 16 }}>
            <Text style={{ color: colors.text, fontWeight: '700', marginBottom: 6 }}>1. Your Siri token (shown once)</Text>
            <Text selectable style={{ color: colors.accent, fontFamily: 'monospace' }}>{d.token}</Text>
            <Button small title="Copy token" onPress={() => Clipboard.setStringAsync(d.token).then(() => notify('Token copied'))} style={{ marginTop: 10, alignSelf: 'flex-start' }} />
          </Card>
          <Card>
            <Text style={{ color: colors.text, fontWeight: '700', marginBottom: 6 }}>2. Add the Shortcut</Text>
            {d.shortcutUrl ? (
              <>
                <Muted>
                  Download it and open the file on your iPhone or Mac, tap “Add Shortcut”, and paste the token when asked. If both use the
                  same Apple ID, adding it once is enough.
                </Muted>
                <Button small title="Get the Shortcut" onPress={() => openUrl(d.shortcutUrl)} style={{ marginTop: 10, alignSelf: 'flex-start' }} />
              </>
            ) : (
              <Muted>
                In the Shortcuts app create a shortcut named “Capture to SignalHub” with two actions:{'\n'}• Dictate Text{'\n'}• Get
                Contents of URL → {d.ingestUrl}{'\n'}   Method POST · Header Authorization: Bearer &lt;token&gt;{'\n'}   JSON body: signal = siri,
                kind = voice_note, text = Dictated Text
              </Muted>
            )}
          </Card>
          <Card>
            <Text style={{ color: colors.text, fontWeight: '700', marginBottom: 6 }}>3. Try it</Text>
            <Muted>“{d.phrase ?? 'Hey Siri, Capture to SignalHub'}” → speak → check the Feed tab.</Muted>
          </Card>
        </>
      ) : null}
    </Screen>
  );
}

function AndroidConnect() {
  const router = useRouter();
  const [state, setState] = useState<'idle' | 'working' | 'done' | 'error'>('idle');
  const [message, setMessage] = useState('');

  async function run() {
    setState('working');
    try {
      const perms = await requestAndroidPermissions();
      const start = await startConnect('android');
      if (start.device?.token) await saveAndroidToken(start.device.token);
      const synced = perms.calls ? await syncCalls() : 0;
      setMessage(
        `${perms.calls ? 'Call log ✓' : 'Call-log permission denied'} · ${perms.mic ? 'Microphone ✓' : 'Microphone denied'}` +
          (synced ? ` · ${synced} recent calls synced` : ''),
      );
      setState('done');
    } catch (e) {
      setMessage(errorMessage(e));
      setState('error');
    }
  }

  if (!isAndroid) {
    return (
      <Screen>
        <H1>Google Android</H1>
        <Muted>Open SignalHub on your Android phone to connect calls and voice notes. The OS only exposes the call log to apps on the phone.</Muted>
      </Screen>
    );
  }
  return (
    <Screen>
      <H1>Google Android</H1>
      <Muted>
        SignalHub captures your phone calls from the Android call log (incoming, outgoing, missed, duration) within seconds of a
        call ending, plus voice notes you dictate on the Feed tab.
      </Muted>
      <Button title="Allow & connect" onPress={run} loading={state === 'working'} style={{ marginTop: 20 }} />
      {message ? <Text style={{ color: state === 'error' ? '#FCA5A5' : colors.muted, marginTop: 12 }}>{message}</Text> : null}
      {state === 'done' ? <Button title="Done" variant="secondary" onPress={() => router.back()} style={{ marginTop: 12 }} /> : null}
    </Screen>
  );
}
