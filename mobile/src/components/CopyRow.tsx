// In simple words: A line of text with a copy button, for example for a key or an address.

import * as Clipboard from 'expo-clipboard';
import { useEffect, useState } from 'react';
import { Text, View } from 'react-native';

import { notify } from '@/lib/ui';
import { MONO, radius, useTheme } from '@/theme';

import { Button, Txt } from './ui';

/** Text the person needs somewhere else, with a Copy button that confirms it worked. */
export function CopyRow({ label, value, secret }: { label: string; value: string; secret?: boolean }) {
  const { c } = useTheme();
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);

  async function copy() {
    if (await Clipboard.setStringAsync(value).catch(() => false)) setCopied(true);
    else notify('Copying is blocked here', 'Select the text and copy it yourself.', 'bad');
  }

  return (
    <View>
      <Txt v="small" tone="muted" style={{ marginBottom: 6 }}>{label}</Txt>
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: c.sunken, borderRadius: radius.md, padding: 6, paddingLeft: 12 }}>
        <Text selectable numberOfLines={secret ? 2 : 1} style={{ flex: 1, fontFamily: MONO, fontSize: 12, lineHeight: 18, color: c.text }}>{value}</Text>
        <Button small variant="secondary" icon={copied ? 'check' : 'copy'} title={copied ? 'Copied' : 'Copy'} onPress={copy} />
      </View>
    </View>
  );
}
