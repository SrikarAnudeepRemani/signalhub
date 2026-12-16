import { Link } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { Button, ErrorText, Field, H1, Muted, Screen } from '@/components/ui';
import { errorMessage } from '@/lib/api';
import { register } from '@/lib/auth';
import { colors } from '@/theme';

export default function Register() {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await register(email, password, name);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Screen style={{ paddingTop: 72 }}>
      <H1>Create your account</H1>
      <Muted>Use your work email if you want the Microsoft Teams bot to recognise you.</Muted>
      <View style={{ height: 24 }} />
      <Field label="Name" value={name} onChangeText={setName} placeholder="Your name" />
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" placeholder="you@company.com" />
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry placeholder="At least 8 characters" help="This MVP is limited to 100 users." />
      <ErrorText>{error}</ErrorText>
      <Button title="Create account" onPress={submit} loading={busy} disabled={!email || password.length < 8} style={{ marginTop: 8 }} />
      <Link href="/login" style={{ color: colors.accent, textAlign: 'center', marginTop: 20, fontWeight: '600' }}>
        Already have an account? Sign in
      </Link>
    </Screen>
  );
}
