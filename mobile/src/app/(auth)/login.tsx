// In simple words: The login page, with a link to reset the password.

import { Stack, useRouter } from 'expo-router';
import { useRef, useState } from 'react';
import { View } from 'react-native';

import { AuthFrame } from '@/components/AuthFrame';
import { Button, ErrorText, Field } from '@/components/ui';
import { authErrorMessage, resetPassword, signIn } from '@/lib/auth';
import { notify } from '@/lib/ui';

export default function Login() {
  const router = useRouter();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submitting = useRef(false);

  async function submit() {
    if (submitting.current || !email || !password) return;
    submitting.current = true;
    setBusy(true);
    setError(null);
    try {
      await signIn(email, password);
    } catch (e) {
      setError(authErrorMessage(e));
      setBusy(false);
    } finally {
      submitting.current = false;
    }
  }

  async function forgot() {
    if (!email.trim()) {
      setError('Enter your email address first, then choose “Forgot your password?” again.');
      return;
    }
    setError(null);
    try {
      await resetPassword(email);
      notify('Check your email', 'If this address has an account, a link to set a new password is on its way.');
    } catch (e) {
      setError(authErrorMessage(e));
    }
  }

  return (
    <AuthFrame title="Sign in" intro="Welcome back. Your signals are waiting.">
      <Stack.Screen options={{ title: 'Sign in · SignalHub' }} />
      <Field label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" autoComplete="email" keyboardType="email-address" placeholder="you@company.com" />
      <Field label="Password" value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password" placeholder="Your password" onSubmitEditing={submit} />
      <ErrorText>{error}</ErrorText>
      <Button title="Sign in" onPress={submit} loading={busy} disabled={!email || !password} />
      <View style={{ marginTop: 14, gap: 2 }}>
        <Button variant="ghost" title="Create an account" onPress={() => router.replace('/register')} />
        <Button variant="ghost" small title="Forgot your password?" onPress={forgot} />
      </View>
    </AuthFrame>
  );
}
