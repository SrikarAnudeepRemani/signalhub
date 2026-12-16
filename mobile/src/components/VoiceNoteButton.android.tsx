// Android voice notes: on-device speech-to-text -> /v1/ingest/device (signal "android").
import { useState } from 'react';
import { StyleSheet, Text, View } from 'react-native';

import { errorMessage } from '@/lib/api';
import { sendVoiceNote } from '@/lib/android';
import { notify } from '@/lib/ui';
import { colors } from '@/theme';

import { Button } from './ui';

let Speech: typeof import('expo-speech-recognition') | null = null;
try {
  Speech = require('expo-speech-recognition'); // native module: present in the EAS build, absent in Expo Go
} catch {
  Speech = null;
}

function RealVoiceNoteButton({ enabled }: { enabled: boolean }) {
  const S = Speech!;
  const [listening, setListening] = useState(false);
  const [text, setText] = useState('');
  const [saving, setSaving] = useState(false);

  S.useSpeechRecognitionEvent('result', (e) => setText(e.results?.[0]?.transcript ?? ''));
  S.useSpeechRecognitionEvent('end', () => setListening(false));
  S.useSpeechRecognitionEvent('error', (e) => {
    setListening(false);
    if (e.error !== 'no-speech' && e.error !== 'aborted') notify('Voice capture error', e.message);
  });

  if (!enabled) return null;

  async function toggle() {
    if (listening) {
      S.ExpoSpeechRecognitionModule.stop();
      return;
    }
    const perm = await S.ExpoSpeechRecognitionModule.requestPermissionsAsync();
    if (!perm.granted) {
      notify('Microphone permission needed');
      return;
    }
    setText('');
    setListening(true);
    S.ExpoSpeechRecognitionModule.start({ lang: 'en-US', interimResults: true, continuous: false });
  }

  async function save() {
    setSaving(true);
    try {
      await sendVoiceNote(text);
      setText('');
    } catch (e) {
      notify('Could not save', errorMessage(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={s.wrap}>
      {text ? <Text style={s.text}>“{text}”</Text> : null}
      <View style={s.row}>
        <Button title={listening ? '■ Stop' : '🎙 Voice note'} onPress={toggle} variant={listening ? 'danger' : 'primary'} style={{ flex: 1 }} />
        {text && !listening ? <Button title="Save" onPress={save} loading={saving} variant="secondary" /> : null}
      </View>
    </View>
  );
}

export function VoiceNoteButton({ enabled }: { enabled: boolean }) {
  if (!Speech) return null;
  return <RealVoiceNoteButton enabled={enabled} />;
}

const s = StyleSheet.create({
  wrap: { padding: 12, borderTopWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  row: { flexDirection: 'row', gap: 8 },
  text: { color: colors.text, fontSize: 14, marginBottom: 8, fontStyle: 'italic' },
});
