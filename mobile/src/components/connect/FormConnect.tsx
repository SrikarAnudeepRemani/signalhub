// In simple words: The connect page with a form, for example for Apple Mail with its app password.

import { useState } from 'react';

import { completeConnect } from '@/lib/connect';
import type { FormField } from '@/lib/types';
import { notify } from '@/lib/ui';

import { Button, ErrorText, Field, Segmented } from '../ui';

import { Frame, Step, StepBody, useAction, useLeave, type ConnectProps } from './parts';

const KEYBOARD = { text: 'default', password: 'default', email: 'email-address', number: 'number-pad' } as const;

/** A signal that needs a few details, such as an app password. The server tests them before it saves anything. */
export function FormConnect({ meta, setup }: ConnectProps) {
  const leave = useLeave();
  const { busy, error, run, clear } = useAction();
  const [chosen, setChosen] = useState(setup.choices[0]?.id);
  const [values, setValues] = useState<Record<string, string>>({});

  const choice = setup.choices.find((o) => o.id === chosen);
  const steps = [...(choice ? [choice.step] : []), ...setup.steps];
  const fields = setup.fields.filter((f) => choice?.values[f.name] === undefined); // the choice already answers the others
  const complete = fields.every((f) => !f.required || values[f.name]?.trim());
  const before = setup.question ? 1 : 0;

  const submit = () =>
    run(async () => {
      const typed = fields.map((f) => [f.name, f.type === 'password' ? values[f.name] ?? '' : (values[f.name] ?? '').trim()]);
      await completeConnect(meta.id, { ...Object.fromEntries(typed), ...choice?.values });
      notify(`${meta.name} is connected`, `New items arrive in your feed within ${meta.mode === 'poll' ? 'a minute' : 'seconds'}.`, 'good');
      leave();
    });

  const input = (f: FormField, last: boolean) => (
    <Field
      key={f.name}
      label={f.label}
      help={f.help}
      placeholder={choice?.placeholders[f.name] ?? f.placeholder ?? undefined}
      value={values[f.name] ?? ''}
      onChangeText={(text) => setValues((old) => ({ ...old, [f.name]: text }))}
      secureTextEntry={f.type === 'password'}
      keyboardType={KEYBOARD[f.type]}
      autoCapitalize="none"
      autoComplete={f.type === 'password' ? 'new-password' : 'off'}
      onSubmitEditing={last ? () => complete && submit() : undefined}
    />
  );

  return (
    <Frame meta={meta} title={`Connect ${meta.name}`} intro={setup.intro}>
      {setup.question && chosen ? (
        <Step n={1} title={setup.question}>
          <Segmented
            stretch
            value={chosen}
            onChange={(id) => {
              setChosen(id);
              clear();
            }}
            options={setup.choices}
          />
        </Step>
      ) : null}
      {steps.map((step, i) => <Step key={step.title} n={before + i + 1} title={step.title}><StepBody step={step} /></Step>)}
      <Step n={before + steps.length + 1} title="Enter it here">
        {fields.map((f, i) => input(f, i === fields.length - 1))}
        <ErrorText>{error}</ErrorText>
        <Button title="Test and connect" onPress={submit} loading={busy} disabled={!complete} style={{ alignSelf: 'flex-start' }} />
      </Step>
    </Frame>
  );
}
