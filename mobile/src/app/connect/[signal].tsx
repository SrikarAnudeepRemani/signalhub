// In simple words: The connect page for signals that need more than a sign-in window, such as a form or a key.

// Signals that need more than a sign-in window. Their steps and texts come from the signal's own connector.
import { useLocalSearchParams } from 'expo-router';

import { FormConnect } from '@/components/connect/FormConnect';
import { KeyConnect } from '@/components/connect/KeyConnect';
import { Frame } from '@/components/connect/parts';
import { PhoneConnect } from '@/components/connect/PhoneConnect';
import { useAuth } from '@/lib/auth';
import { isElsewhere, useCatalog } from '@/lib/catalog';

export default function ConnectScreen() {
  const { signal } = useLocalSearchParams<{ signal: string }>();
  const { user, loading } = useAuth();
  const meta = useCatalog().byId[signal];
  if (loading) return null;
  if (!user) return <Frame title="Sign in first" intro="Open SignalHub and sign in, then connect this signal from the Signals page." />;
  if (!meta) return <Frame title="Unknown signal" intro="Go back and choose a signal from the list." />;

  const { setup } = meta;
  const title = `Connect ${meta.name}`;
  if (!setup) return <Frame meta={meta} title={title} intro="Use the Connect button on the Signals page. It opens the sign-in window." />;
  if (isElsewhere(meta)) return <Frame meta={meta} title={title} intro={setup.elsewhere ?? 'Only the SignalHub app on your phone can connect this signal.'} />;
  if (meta.connect === 'form') return <FormConnect meta={meta} setup={setup} />;
  return meta.platform ? <PhoneConnect meta={meta} setup={setup} /> : <KeyConnect meta={meta} setup={setup} />;
}
