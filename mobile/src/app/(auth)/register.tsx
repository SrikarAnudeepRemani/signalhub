// In simple words: The page where a new user creates an account.

import { Stack, useRouter } from 'expo-router';
import { useRef, useState } from 'react';

import { AuthFrame } from '@/components/AuthFrame';
import { Button, ErrorText, Field } from '@/components/ui';
import { authErrorMessage, register } from '@/lib/auth';

export default function Register() {
  const router = useRouter();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submitting = useRef(false);

  async function submit() {
    if (submitting.current || !email || password.length < 8) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      await register(email, password, name);
    } catch (e) {
      setError(authErrorMessage(e));
      setBusy(false);
    } finally {
      submitting.current = false;
    }
  }

  return (
    <AuthFrame title="Create your account" intro="It takes a minute. Then connect the apps you use.">
      <Stack.Screen options={{ title: 'Create an account · SignalHub' }} />
      <Field label="Name" value={name} onChangeText={setName} autoComplete="name" placeholder="Your name" />
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email" keyboardType="email-address" placeholder="you@company.com" help="Use your work email, so the Microsoft Teams bot recognizes you." />
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="new-password" placeholder="At least 8 characters" onSubmitEditing={submit} />
      <ErrorText>{error}</ErrorText>
      <Button title="Create account" onPress={submit} loading={busy} disabled={!email || password.length < 8} />
      <Button variant="ghost" title="I already have an account" onPress={() => router.replace('/login')} style={{ marginTop: 14 }} />
    </AuthFrame>
  );
}
