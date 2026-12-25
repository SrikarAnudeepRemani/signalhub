// In simple words: The parts that all connect pages share, such as the frame and the numbered steps.

// What every connect page is made of.
import { useRouter } from 'expo-router';
import { useCallback, useState, type ReactNode } from 'react';
import { ScrollView, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { errorMessage } from '@/lib/api';
import { useCatalog, type Setup, type SetupStep, type SignalMeta } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import { openUrl } from '@/lib/ui';
import { radius, useTheme } from '@/theme';

import { Icon } from '../Icon';
import { SignalLogo } from '../SignalLogo';
import { Button, Card, IconButton, Txt } from '../ui';

export type ConnectProps = { meta: SignalMeta; setup: Setup };

/** Back to the page this one was opened from, or to the Signals page when it was opened by a link. */
export function useLeave() {
  const router = useRouter();
  return useCallback(() => (router.canGoBack() ? router.back() : router.replace('/signals')), [router]);
}

/** Runs one action at a time and keeps what went wrong, to show it on the page. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, run, clear: () => setError(null) };
}

export function Frame({ meta, title, intro, children }: { meta?: SignalMeta; title: string; intro: string; children?: ReactNode }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  const insets = useSafeAreaInsets();
  const leave = useLeave();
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

export function Step({ n, title, done, children }: { n: number; title: string; done?: boolean; children: ReactNode }) {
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

/** The text, words to say and link of one step, as the signal's connector wrote them. */
export function StepBody({ step, locked }: { step: SetupStep; locked?: boolean }) {
  const { c } = useTheme();
  const { fromServer } = useCatalog();
  const { link, quote, text } = step;
  return (
    <>
      {quote ? (
        <View style={{ backgroundColor: c.sunken, borderRadius: radius.md, padding: 12 }}>
          <Txt v="strong">“{quote}”</Txt>
          {text ? <Txt v="small" tone="muted" style={{ marginTop: 2 }}>{text}</Txt> : null}
        </View>
      ) : text ? (
        <Txt v="small" tone="muted">{text}</Txt>
      ) : null}
      {link?.url ? (
        <Button small variant="secondary" icon="arrow-up-right" title={link.label} disabled={locked} onPress={() => openUrl(link.url)} style={{ marginTop: 12, alignSelf: 'flex-start' }} />
      ) : link && fromServer ? (
        <Txt v="small" tone="faint" style={{ marginTop: 10 }}>This link is not set up on the server yet.</Txt>
      ) : null}
    </>
  );
}
