import * as Clipboard from 'expo-clipboard';
import { useState } from 'react';
import { Text, View } from 'react-native';

import { Button, Card, Muted, Screen, Section } from '@/components/ui';
import { callLogAvailable, syncCalls } from '@/lib/android';
import { api, errorMessage } from '@/lib/api';
import { signOutUser, useAuth } from '@/lib/auth';
import { config } from '@/lib/config';
import { useConnections } from '@/lib/live';
import { confirmAction, notify } from '@/lib/ui';
import { colors } from '@/theme';

export default function Settings() {
  const { user } = useAuth();
  const { connections } = useConnections(user?.uid);
  const [pat, setPat] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const mcpUrl = `${config.apiBaseUrl}/mcp`;

  async function createPat() {
    setBusy('pat');
    try {
      const res = await api<{ token: string }>('/v1/tokens', { json: { label: 'MCP / AI assistant' } });
      setPat(res.token);
    } catch (e) {
      notify('Could not create token', errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  async function copy(value: string) {
    await Clipboard.setStringAsync(value);
    notify('Copied');
  }

  async function deleteAccount() {
    const ok = await confirmAction('Delete account?', 'Disconnects every signal, revokes access and deletes all captured data. This cannot be undone.', 'Delete', true);
    if (!ok) return;
    try {
      await api('/v1/me', { method: 'DELETE' });
      await signOutUser();
    } catch (e) {
      notify('Delete failed', errorMessage(e));
    }
  }

  return (
    <Screen>
      <Section title="Account" />
      <Card>
        <Text style={{ color: colors.text, fontWeight: '700' }}>{user?.email}</Text>
        <Muted>Signed in with Firebase Authentication</Muted>
        <Button title="Sign out" variant="secondary" small onPress={() => signOutUser()} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
      </Card>

      <Section title="AI assistants & Glean (MCP)" />
      <Card>
        <Muted>
          Use SignalHub from Glean, Claude, Microsoft Copilot or any MCP client. Create a personal token and add this server:
        </Muted>
        <Text selectable style={{ color: colors.accent, marginTop: 8, fontWeight: '600' }}>{mcpUrl}</Text>
        {pat ? (
          <View style={{ marginTop: 12 }}>
            <Muted>Your token (shown once):</Muted>
            <Text selectable style={{ color: colors.text, fontFamily: 'monospace', marginTop: 4 }}>{pat}</Text>
            <View style={{ flexDirection: 'row', gap: 8, marginTop: 10 }}>
              <Button small title="Copy token" onPress={() => copy(pat)} />
              <Button small variant="secondary" title="Copy Claude Code command" onPress={() => copy(`claude mcp add --transport http signalhub ${mcpUrl} --header "Authorization: Bearer ${pat}"`)} />
            </View>
          </View>
        ) : (
          <Button small title="Create MCP token" onPress={createPat} loading={busy === 'pat'} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
        )}
      </Card>

      {callLogAvailable && connections.android?.status === 'connected' ? (
        <>
          <Section title="Android phone" />
          <Card>
            <Muted>Calls are captured automatically while SignalHub runs. Sync manually if needed.</Muted>
            <Button
              small
              variant="secondary"
              title="Sync calls now"
              loading={busy === 'calls'}
              onPress={async () => {
                setBusy('calls');
                try {
                  const n = await syncCalls();
                  notify(`${n} call(s) synced`);
                } catch (e) {
                  notify('Call sync failed', errorMessage(e));
                } finally {
                  setBusy(null);
                }
              }}
              style={{ marginTop: 12, alignSelf: 'flex-start' }}
            />
          </Card>
        </>
      ) : null}

      <Section title="About" />
      <Card>
        <Muted>SignalHub MVP · API {config.apiBaseUrl || '(not set)'}</Muted>
        <Muted>Cloud Run + Pub/Sub + Firestore on Google Cloud · data retained 30 days</Muted>
      </Card>

      <Button title="Delete my account" variant="danger" onPress={deleteAccount} style={{ marginTop: 16 }} />
    </Screen>
  );
}
