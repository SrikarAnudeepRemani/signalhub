import { Link } from 'expo-router';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { Button, ErrorText, Field, H1, Muted, Screen } from '@/components/ui';
import { errorMessage } from '@/lib/api';
import { signIn } from '@/lib/auth';
import { colors } from '@/theme';

export default function Login() {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password);
    } catch (e) {
      setError(errorMessage(e).includes('invalid-credential') ? 'Wrong email or password' : errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen style={{ paddingTop: 72 }}>
      <Text style={{ color: colors.accent, fontWeight: '800', letterSpacing: 2, marginBottom: 10 }}>◉ SIGNALHUB</Text>
      <H1>All your signals, one place.</H1>
      <Muted>Slack, Teams, Outlook, Apple Mail, Siri, Android, Google & Outlook Calendar — captured in near real time.</Muted>
      <View style={{ height: 28 }} />
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" placeholder="you@company.com" />
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry placeholder="••••••••" onSubmitEditing={submit} />
      <ErrorText>{error}</ErrorText>
      <Button title="Sign in" onPress={submit} loading={busy} disabled={!email || !password} style={{ marginTop: 8 }} />
      <Link href="/register" style={{ color: colors.accent, textAlign: 'center', marginTop: 20, fontWeight: '600' }}>
        New here? Create an account
      </Link>
    </Screen>
  );
}
