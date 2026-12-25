// In simple words: The button that records a voice note on an Android phone. The phone turns the speech into
// text, and we send the text.

// Android voice notes: the phone turns speech into text, the text is sent like a call (lib/android.ts).
import { useState } from 'react';
import { View } from 'react-native';

import { sendVoiceNote } from '@/lib/android';
import { errorMessage } from '@/lib/api';
import { notify } from '@/lib/ui';
import { useTheme } from '@/theme';

import { Button, Txt } from './ui';

let Speech: typeof import('expo-speech-recognition') | null = null;
try {
  Speech = require('expo-speech-recognition'); // native module: present in our build, absent in Expo Go
} catch {
  Speech = null;
}

function RealVoiceNoteButton({ enabled }: { enabled: boolean }) {
  const S = Speech!;
  const { c } = useTheme();
  const [listening, setListening] = useState(false);
  const [text, setText] = useState('');
  const [saving, setSaving] = useState(false);

  S.useSpeechRecognitionEvent('result', (e) => setText(e.results?.[0]?.transcript ?? ''));
  S.useSpeechRecognitionEvent('end', () => setListening(false));
  S.useSpeechRecognitionEvent('error', (e) => {
    setListening(false);
    if (e.error !== 'no-speech' && e.error !== 'aborted') notify('The voice note did not work', e.message, 'bad');
  });

  if (!enabled) return null;

  async function toggle() {
    if (listening) {
      S.ExpoSpeechRecognitionModule.stop();
      return;
    }
    const perm = await S.ExpoSpeechRecognitionModule.requestPermissionsAsync();
    if (!perm.granted) {
      notify('SignalHub needs the microphone', 'Allow it in the phone settings to speak notes.', 'bad');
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
      notify('The note was not saved', errorMessage(e), 'bad');
    } finally {
      setSaving(false);
    }
  }

  return (
    <View style={{ padding: 12, gap: 10, borderTopWidth: 1, borderColor: c.border, backgroundColor: c.surface }}>
      {text ? <Txt>“{text}”</Txt> : null}
      <View style={{ flexDirection: 'row', gap: 8 }}>
        <Button title={listening ? 'Stop' : 'Speak a note'} icon={listening ? 'square' : 'mic'} onPress={toggle} variant={listening ? 'danger' : text ? 'secondary' : 'primary'} style={{ flex: 1 }} />
        {text && !listening ? <Button title="Save" icon="check" onPress={save} loading={saving} style={{ flex: 1 }} /> : null}
      </View>
    </View>
  );
}

export function VoiceNoteButton({ enabled }: { enabled: boolean }) {
  if (!Speech) return null;
  return <RealVoiceNoteButton enabled={enabled} />;
}
