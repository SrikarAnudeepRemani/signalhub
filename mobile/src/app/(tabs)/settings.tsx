// In simple words: The Settings page: the account, light or dark theme, and personal keys for AI assistants.

import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { Platform, View } from 'react-native';

import { askSignOut } from '@/components/AppNav';
import { CopyRow } from '@/components/CopyRow';
import { Icon, type IconName } from '@/components/Icon';
import { Button, IconButton, Page, Panel, Segmented, Txt } from '@/components/ui';
import { callLogAvailable, isAndroid, syncCalls } from '@/lib/android';
import { api, errorMessage } from '@/lib/api';
import { signOutUser, useAuth } from '@/lib/auth';
import { useCatalog } from '@/lib/catalog';
import { config } from '@/lib/config';
import { useLayout } from '@/lib/layout';
import { useConnections } from '@/lib/live';
import { isInTeams } from '@/lib/platform/teams';
import { dayName, toDate } from '@/lib/time';
import { confirmAction, notify, openUrl } from '@/lib/ui';
import { useTheme, type Appearance } from '@/theme';

type Key = { id: string; label?: string | null; createdAt?: string | null };

export default function Settings() {
  const { user } = useAuth();
  const { content } = useLayout();
  const { connections } = useConnections(user?.uid);
  const { retentionDays, webBaseUrl, thisPhone } = useCatalog();
  const columns = content >= 900;

  async function deleteAccount() {
    const ok = await confirmAction('Delete your account?', 'This disconnects every signal, gives up all access and deletes everything captured. It cannot be undone.', 'Delete everything', true);
    if (!ok) return;
    try {
      await api('/v1/me', { method: 'DELETE' });
      await signOutUser();
    } catch (e) {
      notify('The account was not deleted', errorMessage(e), 'bad');
    }
  }

  const account = (
    <Panel title="Account">
      <Txt v="strong">{user?.displayName || user?.email}</Txt>
      {user?.displayName ? <Txt v="small" tone="muted">{user.email}</Txt> : null}
      <Button small variant="secondary" icon="log-out" title="Sign out" onPress={askSignOut} style={{ marginTop: 14, alignSelf: 'flex-start' }} />
    </Panel>
  );

  const privacy = (
    <Panel title="Privacy">
      <View style={{ gap: 10 }}>
        <Point icon="shield-check">Sign-in keys for your apps are encrypted with Google Cloud KMS.</Point>
        <Point icon="clock">Captured items are deleted automatically after {retentionDays} days.</Point>
        <Point icon="user">Only you can read your items.</Point>
      </View>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 16 }}>
        <Button small variant="secondary" title="Privacy page" icon="arrow-up-right" onPress={() => openUrl(`${webBaseUrl}/privacy.html`)} />
        <Button small variant="danger" title="Delete my account" icon="trash-2" onPress={deleteAccount} />
      </View>
    </Panel>
  );

  const left = (
    <>
      {account}
      <AppearancePanel />
      {privacy}
    </>
  );
  const right = (
    <>
      <AiAccess />
      <TeamsPanel />
      <Phones capturing={!!thisPhone && connections[thisPhone.id]?.status === 'connected'} />
    </>
  );

  return (
    <Page title="Settings">
      <View style={{ flexDirection: columns ? 'row' : 'column', gap: 16, alignItems: columns ? 'flex-start' : 'stretch' }}>
        <View style={{ flex: columns ? 1 : undefined, gap: 16, minWidth: 0 }}>{left}</View>
        <View style={{ flex: columns ? 1.5 : undefined, gap: 16, minWidth: 0 }}>{right}</View>
      </View>
    </Page>
  );
}

function Point({ icon, children }: { icon: IconName; children: ReactNode }) {
  const { c } = useTheme();
  return (
    <View style={{ flexDirection: 'row', gap: 10 }}>
      <View style={{ paddingTop: 2 }}><Icon name={icon} size={16} color={c.faint} /></View>
      <Txt v="small" tone="muted" style={{ flex: 1 }}>{children}</Txt>
    </View>
  );
}

function AppearancePanel() {
  const { appearance, setAppearance, followsTeams } = useTheme();
  return (
    <Panel title="Appearance">
      {followsTeams ? (
        <Txt v="small" tone="muted">SignalHub follows the theme you chose in Microsoft Teams.</Txt>
      ) : (
        <Segmented<Appearance>
          stretch
          value={appearance}
          onChange={setAppearance}
          options={[
            { id: 'light', label: 'Light', icon: 'sun' },
            { id: 'dark', label: 'Dark', icon: 'moon' },
            { id: 'system', label: 'Device', icon: 'monitor' },
          ]}
        />
      )}
    </Panel>
  );
}

function AiAccess() {
  const { c } = useTheme();
  const [keys, setKeys] = useState<Key[] | null>(null);
  const [created, setCreated] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const server = `${config.apiBaseUrl}/mcp`;

  const load = useCallback(() => {
    api<{ tokens: Key[] }>('/v1/tokens').then((r) => setKeys(r.tokens), () => setKeys([]));
  }, []);
  useEffect(load, [load]);

  async function create() {
    setBusy(true);
    try {
      const res = await api<{ token: string }>('/v1/tokens', { json: { label: 'AI assistant' } });
      setCreated(res.token);
      load();
    } catch (e) {
      notify('The key was not created', errorMessage(e), 'bad');
    } finally {
      setBusy(false);
    }
  }

  async function remove(key: Key) {
    if (!(await confirmAction('Remove this key?', 'Assistants that use it lose access right away.', 'Remove', true))) return;
    try {
      await api(`/v1/tokens/${key.id}`, { method: 'DELETE' });
      setCreated(null);
      load();
    } catch (e) {
      notify('The key was not removed', errorMessage(e), 'bad');
    }
  }

  return (
    <Panel title="Glean and AI assistants">
      <Txt v="small" tone="muted">
        Ask Glean, Claude or Microsoft Copilot about your signals. They connect to one address with a personal key and see only your items.
      </Txt>
      <View style={{ gap: 12, marginTop: 14 }}>
        <CopyRow label="Server address (MCP)" value={server} />
        {created ? (
          <>
            <CopyRow label="Your new key. It is shown only once" value={created} secret />
            <CopyRow label="Command for Claude Code" value={`claude mcp add --transport http signalhub ${server} --header "Authorization: Bearer ${created}"`} secret />
          </>
        ) : (
          <Button small icon="key-round" title="Create a key" onPress={create} loading={busy} style={{ alignSelf: 'flex-start' }} />
        )}
      </View>
      {keys?.length ? (
        <View style={{ marginTop: 16, borderTopWidth: 1, borderColor: c.border, paddingTop: 8 }}>
          {keys.map((k) => {
            const at = toDate(k.createdAt);
            return (
              <View key={k.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 10, minHeight: 40 }}>
                <Icon name="key-round" size={15} color={c.faint} />
                <Txt v="small" numberOfLines={1} style={{ flex: 1 }}>{k.label || 'Key'}</Txt>
                {at ? <Txt v="caption" tone="faint" style={{ fontWeight: '400' }}>Created {dayName(at)}</Txt> : null}
                <IconButton size={32} icon="trash-2" label="Remove this key" onPress={() => remove(k)} />
              </View>
            );
          })}
        </View>
      ) : null}
    </Panel>
  );
}

function TeamsPanel() {
  const { c } = useTheme();
  const { signals } = useCatalog();
  const commands = [['status', 'which signals are connected'], ['recent', 'the newest items'], ['today', 'a short summary of the day'], ['search budget', 'find anything captured'], [`connect ${signals[0].name.toLowerCase()}`, 'connect a signal from the chat']];
  return (
    <Panel title="Microsoft Teams">
      <Txt v="small" tone="muted">
        {isInTeams() ? 'You are using SignalHub inside Teams. You can also chat with the SignalHub bot:' : 'SignalHub also runs inside Teams, with the same pages in a tab and a bot that answers in chat:'}
      </Txt>
      <View style={{ marginTop: 12, gap: 7 }}>
        {commands.map(([command, meaning]) => (
          <View key={command} style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
            <View style={{ backgroundColor: c.sunken, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 2, minWidth: 112 }}>
              <Txt v="small" style={{ fontWeight: '600' }}>{command}</Txt>
            </View>
            <Txt v="small" tone="muted" style={{ flex: 1 }}>{meaning}</Txt>
          </View>
        ))}
      </View>
    </Panel>
  );
}

function Phones({ capturing }: { capturing: boolean }) {
  const { webBaseUrl } = useCatalog();
  const [busy, setBusy] = useState(false);

  async function sync() {
    setBusy(true);
    try {
      const n = await syncCalls();
      notify(n ? `${n} ${n === 1 ? 'call' : 'calls'} sent` : 'No new calls', undefined, 'good');
    } catch (e) {
      notify('Calls were not sent', errorMessage(e), 'bad');
    } finally {
      setBusy(false);
    }
  }

  if (isAndroid) {
    if (!callLogAvailable || !capturing) return null;
    return (
      <Panel title="This phone">
        <Txt v="small" tone="muted">Calls are captured by themselves while SignalHub is running.</Txt>
        <Button small variant="secondary" icon="refresh-cw" title="Send calls now" loading={busy} onPress={sync} style={{ marginTop: 14, alignSelf: 'flex-start' }} />
      </Panel>
    );
  }
  if (Platform.OS !== 'web' || isInTeams()) return null;
  return (
    <Panel title="On your phone">
      <View style={{ gap: 14 }}>
        <View>
          <Txt v="strong">iPhone</Txt>
          <Txt v="small" tone="muted" style={{ marginTop: 2 }}>Open this page in Safari, tap Share, then “Add to Home Screen”. SignalHub opens full screen with its own icon.</Txt>
        </View>
        <View>
          <Txt v="strong">Android</Txt>
          <Txt v="small" tone="muted" style={{ marginTop: 2 }}>The Android app also captures phone calls and voice notes.</Txt>
          <Button small variant="secondary" icon="download" title="Get the Android app" onPress={() => openUrl(`${webBaseUrl}/download/signalhub.apk`)} style={{ marginTop: 10, alignSelf: 'flex-start' }} />
        </View>
      </View>
    </Panel>
  );
}
