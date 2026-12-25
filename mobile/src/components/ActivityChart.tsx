// In simple words: The bar chart on the Overview page. It shows what was captured in the last 24 hours or 7
// days.

// What was captured over the last 24 hours or 7 days, stacked by group. Hover, focus or tap a bar for its numbers;
// the table button shows every value as text.
import { useState } from 'react';
import { View } from 'react-native';

import { useCatalog, type CategoryMeta } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import type { Bucket } from '@/lib/types';
import { radius, useTheme } from '@/theme';

import { IconButton, Panel, Press, Segmented, Txt } from './ui';

const PLOT = 176;
const GAP = 2; // surface colour between stacked parts, so neighbours read apart without outlines
type Range = 'hours' | 'days';
type Group = CategoryMeta & { color: string };

/** Smallest round scale that fits: whole numbers only, because items cannot be halved. */
export function scale(max: number): { top: number; ticks: number[] } {
  const step = [1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000].find((s) => s * 4 >= max) ?? Math.ceil(max / 4 / 1000) * 1000;
  const count = Math.max(2, Math.ceil(max / step));
  return { top: step * count, ticks: Array.from({ length: count + 1 }, (_, i) => i * step) };
}

const hour = (d: Date) => d.toLocaleTimeString([], { hour: 'numeric' });
const weekday = (d: Date) => d.toLocaleDateString([], { weekday: 'short' });

export function ActivityChart({ hours, days }: { hours: Bucket[]; days: Bucket[] }) {
  const { c } = useTheme();
  const { phone } = useLayout();
  // Colours follow the order of the groups. More groups than colours: the rest is grey, with its name beside it.
  const groups: Group[] = useCatalog().categories.map((k, i) => ({ ...k, color: c.series[i] ?? c.faint }));
  const [range, setRange] = useState<Range>('hours');
  const [table, setTable] = useState(false);
  const [active, setActive] = useState<number | null>(null);

  const buckets = range === 'hours' ? hours : days;
  const total = buckets.reduce((n, b) => n + b.total, 0);
  const { top, ticks } = scale(Math.max(...buckets.map((b) => b.total), 0));
  const name = (b: Bucket, i: number) => {
    const d = new Date(b.start);
    if (range === 'days') return i === buckets.length - 1 ? 'Today' : d.toLocaleDateString([], { weekday: 'long', month: 'short', day: 'numeric' });
    return `${hour(d)} – ${hour(new Date(d.getTime() + 3_600_000))}`;
  };
  const every = range === 'days' ? 1 : phone ? 6 : 4;
  const shown = active !== null && buckets[active] ? active : null;

  const controls = (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 4 }}>
      <Segmented
        value={range}
        onChange={(r) => {
          setActive(null);
          setRange(r);
        }}
        options={[{ id: 'hours', label: '24 hours' }, { id: 'days', label: '7 days' }]}
      />
      <IconButton icon={table ? 'chart-column' : 'table-2'} label={table ? 'Show the chart' : 'Show as a table'} onPress={() => setTable((t) => !t)} />
    </View>
  );

  return (
    <Panel title="Activity" right={controls}>
      {table ? (
        <Table groups={groups} buckets={buckets.map((b, i) => ({ ...b, name: name(b, i) })).filter((b) => range === 'days' || b.total)} total={total} />
      ) : (
        <View style={{ flexDirection: 'row' }}>
          <View style={{ width: 30, height: PLOT }}>
            {ticks.map((t) => (
              <Txt key={t} v="caption" tone="faint" style={{ position: 'absolute', right: 8, bottom: (t / top) * PLOT - 8, fontWeight: '400', fontVariant: ['tabular-nums'] }}>{t}</Txt>
            ))}
          </View>
          <View style={{ flex: 1 }}>
            <View style={{ height: PLOT }}>
              {ticks.map((t) => (
                <View key={t} style={{ position: 'absolute', left: 0, right: 0, bottom: (t / top) * PLOT, height: 1, backgroundColor: t ? c.border : c.borderStrong }} />
              ))}
              <View style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, flexDirection: 'row' }}>
                {buckets.map((b, i) => (
                  <Press
                    key={b.start}
                    accessibilityRole="none"
                    accessibilityLabel={`${name(b, i)}: ${b.total} captured${groups.filter((k) => b.counts[k.id]).map((k) => `, ${b.counts[k.id]} ${k.label.toLowerCase()}`).join('')}`}
                    onHoverIn={() => setActive(i)}
                    onHoverOut={() => setActive((v) => (v === i ? null : v))}
                    onFocus={() => setActive(i)}
                    onBlur={() => setActive((v) => (v === i ? null : v))}
                    onPress={() => setActive(i)}
                    style={() => ({ flex: 1, height: PLOT, alignItems: 'center', justifyContent: 'flex-end', backgroundColor: shown === i ? c.sunken : 'transparent', borderTopLeftRadius: 6, borderTopRightRadius: 6, opacity: 1 })}
                  >
                    <Bar groups={groups} bucket={b} top={top} />
                  </Press>
                ))}
              </View>
              {total === 0 ? (
                <View pointerEvents="none" style={{ position: 'absolute', top: 0, right: 0, bottom: 0, left: 0, alignItems: 'center', justifyContent: 'center' }}>
                  <Txt v="small" tone="muted" style={{ backgroundColor: c.surface, paddingHorizontal: 12, textAlign: 'center' }}>
                    {range === 'hours' ? 'Nothing captured in the last 24 hours' : 'Nothing captured in the last 7 days'}
                  </Txt>
                </View>
              ) : null}
              {shown !== null && total > 0 ? <Readout groups={groups} bucket={buckets[shown]} title={name(buckets[shown], shown)} at={(shown + 0.5) / buckets.length} /> : null}
            </View>
            <View style={{ flexDirection: 'row', marginTop: 6, height: 18 }}>
              {buckets.map((b, i) => {
                const last = i === buckets.length - 1;
                const visible = range === 'days' || (buckets.length - 1 - i) % every === 0;
                return (
                  <View key={b.start} style={{ flex: 1, alignItems: 'center' }}>
                    {visible ? (
                      <View style={{ width: 64, alignItems: last && range === 'hours' ? 'flex-end' : 'center', marginRight: last && range === 'hours' ? 40 : 0 }}>
                        <Txt v="caption" tone={last ? 'text' : 'faint'} numberOfLines={1} style={{ fontWeight: last ? '600' : '400' }}>
                          {range === 'days' ? (last ? 'Today' : weekday(new Date(b.start))) : last ? 'Now' : hour(new Date(b.start))}
                        </Txt>
                      </View>
                    ) : null}
                  </View>
                );
              })}
            </View>
          </View>
        </View>
      )}

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', columnGap: 18, rowGap: 6, marginTop: 14 }}>
        {groups.map((k) => (
          <View key={k.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 7 }}>
            <View style={{ width: 10, height: 10, borderRadius: 3, backgroundColor: k.color }} />
            <Txt v="small" tone="muted">{k.label}</Txt>
            <Txt v="small" style={{ fontWeight: '600' }}>{buckets.reduce((n, b) => n + (b.counts[k.id] ?? 0), 0)}</Txt>
          </View>
        ))}
      </View>
    </Panel>
  );
}

function Bar({ groups, bucket, top }: { groups: Group[]; bucket: Bucket; top: number }) {
  const parts = groups.filter((k) => bucket.counts[k.id] > 0);
  return (
    <View style={{ width: '62%', maxWidth: 24, flexDirection: 'column-reverse', gap: GAP }}>
      {parts.map((k, i) => {
        const end = i === parts.length - 1;
        return (
          <View
            key={k.id}
            style={{ height: Math.max(3, (bucket.counts[k.id] / top) * PLOT - (end ? 0 : GAP)), backgroundColor: k.color, borderTopLeftRadius: end ? 4 : 0, borderTopRightRadius: end ? 4 : 0 }}
          />
        );
      })}
    </View>
  );
}

function Readout({ groups, bucket, title, at }: { groups: Group[]; bucket: Bucket; title: string; at: number }) {
  const { c } = useTheme();
  const parts = groups.filter((k) => bucket.counts[k.id] > 0);
  // Beside the bar, on whichever half has room
  const side = at < 0.5 ? { left: `${Math.min(at * 100 + 4, 60)}%` as const } : { right: `${Math.min((1 - at) * 100 + 4, 60)}%` as const };
  return (
    <View pointerEvents="none" style={[{ position: 'absolute', top: 4, minWidth: 158, backgroundColor: c.surface, borderRadius: radius.md, borderWidth: 1, borderColor: c.border, padding: 11, boxShadow: c.shadowRaised }, side]}>
      <Txt v="caption" tone="muted">{title}</Txt>
      <Txt v="heading" style={{ marginTop: 2 }}>{bucket.total} captured</Txt>
      {parts.map((k) => (
        <View key={k.id} style={{ flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 4 }}>
          <View style={{ width: 10, height: 3, borderRadius: 2, backgroundColor: k.color }} />
          <Txt v="small" style={{ fontWeight: '600' }}>{bucket.counts[k.id]}</Txt>
          <Txt v="small" tone="muted">{k.label}</Txt>
        </View>
      ))}
    </View>
  );
}

function Table({ groups, buckets, total }: { groups: Group[]; buckets: (Bucket & { name: string })[]; total: number }) {
  const { c } = useTheme();
  const row = (key: string, cells: string[], head = false) => (
    <View key={key} accessibilityRole={head ? 'header' : undefined} style={{ flexDirection: 'row', paddingVertical: 7, borderBottomWidth: 1, borderColor: c.border }}>
      {cells.map((cell, i) => (
        <Txt key={i} v="small" tone={head ? 'muted' : 'text'} numberOfLines={1} style={{ flex: i ? 1 : 2.4, textAlign: i ? 'right' : 'left', fontWeight: head || i === cells.length - 1 ? '600' : '400', fontVariant: ['tabular-nums'] }}>{cell}</Txt>
      ))}
    </View>
  );
  return (
    <View style={{ minHeight: PLOT + 24 }}>
      {row('head', ['Time', ...groups.map((k) => k.short), 'Total'], true)}
      {buckets.map((b) => row(b.start, [b.name, ...groups.map((k) => String(b.counts[k.id] ?? 0)), String(b.total)]))}
      {total === 0 ? <Txt v="small" tone="muted" style={{ paddingVertical: 14 }}>Nothing captured in this period.</Txt> : null}
    </View>
  );
}
