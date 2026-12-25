// In simple words: The Overview page: today's numbers, the activity chart, the next meetings and the newest
// items.

import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { View } from 'react-native';

import { ActivityChart } from '@/components/ActivityChart';
import { Icon, type IconName } from '@/components/Icon';
import { ItemRow, useFresh } from '@/components/ItemRow';
import { ItemSheet } from '@/components/ItemSheet';
import { NewEvent } from '@/components/NewEvent';
import { SignalLogo } from '@/components/SignalLogo';
import { Button, Card, Dot, Empty, LivePill, Page, Panel, Press, Skeleton, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { useCatalog, type SignalMeta } from '@/lib/catalog';
import { useLayout } from '@/lib/layout';
import { useConnections, useItems } from '@/lib/live';
import { daySummary, nextMeetings, useOverview } from '@/lib/overview';
import { statusOf } from '@/lib/signals';
import { clock, dayName, formatLatency, plainDate, timeAgo, useNow } from '@/lib/time';
import type { Item, Meeting } from '@/lib/types';
import { openUrl } from '@/lib/ui';
import { radius, useTheme } from '@/theme';

const NEWEST = 7;

export default function OverviewPage() {
  const { user } = useAuth();
  const router = useRouter();
  const { phone, content } = useLayout();
  const now = useNow();
  const { signals, categories } = useCatalog();
  const { connections, ready: known, live } = useConnections(user?.uid);
  const { items, ready } = useItems(user?.uid, null, 30);
  const { data, error, reload } = useOverview(user?.uid, items);
  const fresh = useFresh(items, ready);
  const [open, setOpen] = useState<Item | null>(null);

  const meetings = useMemo(() => nextMeetings(connections, 4, now), [connections, now]);
  const connected = signals.filter((s) => connections[s.id]?.status === 'connected').length;
  const problems = signals.filter((s) => statusOf(connections[s.id]).tone === 'bad');
  const firstName = user?.displayName?.trim().split(/\s+/)[0];
  const hour = new Date(now).getHours();
  const greeting = `Good ${hour < 12 ? 'morning' : hour < 18 ? 'afternoon' : 'evening'}${firstName ? `, ${firstName}` : ''}`;
  const calendars = signals.some((s) => connections[s.id]?.status === 'connected' && connections[s.id]?.upcoming);
  const columns = content >= 900;

  const activity = data ? (
    <ActivityChart hours={data.hours} days={data.days} />
  ) : (
    <Panel title="Activity">
      {error ? (
        <Empty icon="circle-alert" title="The numbers could not be loaded" text={error} action={<Button small variant="secondary" icon="refresh-cw" title="Try again" onPress={reload} />} />
      ) : (
        <Skeleton height={234} />
      )}
    </Panel>
  );

  const newest = (
    <Panel
      title="Just captured"
      right={items.length ? <Button small flush variant="ghost" title="Open the feed" onPress={() => router.navigate('/feed')} /> : undefined}
      style={{ paddingBottom: 8 }}
    >
      <View style={{ marginHorizontal: -12, marginTop: -6 }}>
        {!ready ? (
          <View style={{ paddingHorizontal: 12, gap: 14, paddingBottom: 12 }}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={44} />)}</View>
        ) : items.length ? (
          items.slice(0, NEWEST).map((item, i, shown) => (
            <ItemRow key={item.id} item={item} fresh={fresh.has(item.id)} relative last={i === shown.length - 1} onPress={() => setOpen(item)} />
          ))
        ) : (
          <Empty icon="inbox" title="Nothing captured yet" text={connected ? 'New messages, emails, notes and events appear here within seconds.' : 'Connect a signal, then send yourself a message to see it arrive.'} />
        )}
      </View>
    </Panel>
  );

  const next = (
    <Panel title="Next meetings" note="From your calendars, next 7 days" right={<NewEvent connections={connections} />}>
      {!known ? (
        <Skeleton height={92} />
      ) : meetings.length ? (
        <View style={{ gap: 4 }}>{meetings.map((m, i) => <MeetingRow key={`${m.signal}${m.id}${m.start}`} meeting={m} now={now} first={i === 0} />)}</View>
      ) : (
        <Empty icon="calendar" title={calendars ? 'No meetings ahead' : 'No calendar connected'} text={calendars ? 'The next 7 days are free in your connected calendars.' : 'Connect a calendar to see what is next.'} />
      )}
    </Panel>
  );

  const health = (
    <Panel title="Signal health" right={<Button small flush variant="ghost" title="Manage" onPress={() => router.navigate('/signals')} />}>
      <View style={{ gap: 11 }}>
        {signals.map((s) => (
          <HealthRow key={s.id} signal={s} label={statusOf(connections[s.id])} last={connections[s.id]?.lastEventAt ? timeAgo(connections[s.id]?.lastEventAt) : null} />
        ))}
      </View>
    </Panel>
  );

  return (
    <Page
      title={greeting}
      subtitle={known && data ? daySummary(data.today, categories, connected, meetings, new Date(now)) : 'Loading your day…'}
      right={<LivePill live={live} />}
    >
      {known && ready && !connected && !items.length ? <Welcome onPress={() => router.navigate('/signals')} /> : null}

      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: phone ? 10 : 16 }}>
        <Stat icon="radio" label="Signals connected" value={known ? `${connected} of ${signals.length}` : null} note={connected === signals.length ? 'Everything is listening' : `${signals.length - connected} more available`} onPress={() => router.navigate('/signals')} />
        <Stat icon="inbox" label="Captured today" value={data ? data.today.total.toLocaleString() : error ? '–' : null} note={data ? `${data.days.reduce((n, d) => n + d.total, 0).toLocaleString()} in the last 7 days` : ''} onPress={() => router.navigate('/feed')} />
        <Stat
          icon="zap"
          label="Typical speed"
          value={data ? formatLatency(data.capture.typicalMs) ?? '–' : error ? '–' : null}
          note={data?.capture.samples ? `From event to feed, ${data.capture.samples} live ${data.capture.samples === 1 ? 'capture' : 'captures'}` : 'Measured on your first live capture'}
        />
        <Stat
          icon={problems.length ? 'circle-alert' : 'shield-check'}
          tone={problems.length ? 'bad' : 'good'}
          label="Needs attention"
          value={known ? String(problems.length) : null}
          note={problems.length ? problems.map((p) => p.name).join(', ') : 'No problems found'}
          onPress={() => router.navigate('/signals')}
        />
      </View>

      {columns ? (
        <View style={{ flexDirection: 'row', gap: 16, marginTop: 16, alignItems: 'flex-start' }}>
          <View style={{ flex: 1.85, gap: 16, minWidth: 0 }}>{activity}{newest}</View>
          <View style={{ flex: 1, gap: 16, minWidth: 0 }}>{next}{health}</View>
        </View>
      ) : (
        <View style={{ gap: phone ? 12 : 16, marginTop: phone ? 12 : 16 }}>{newest}{next}{activity}{health}</View>
      )}
      <ItemSheet item={open} onClose={() => setOpen(null)} />
    </Page>
  );
}

function Stat({ icon, label, value, note, tone, onPress }: { icon: IconName; label: string; value: string | null; note: string; tone?: 'good' | 'bad'; onPress?: () => void }) {
  const { c } = useTheme();
  const { content, phone } = useLayout();
  const four = content >= 860;
  const body = (
    <>
      <View style={{ flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 }}>
        <Txt v="small" tone="muted" numberOfLines={1} style={{ flexShrink: 1 }}>{label}</Txt>
        <Icon name={icon} size={16} color={tone ? c[tone] : c.faint} />
      </View>
      {value === null ? <Skeleton height={30} width={72} style={{ marginTop: 8 }} /> : <Txt v="display" numberOfLines={1} style={{ marginTop: 6, fontSize: phone ? 25 : 28 }}>{value}</Txt>}
      <Txt v="caption" tone={tone === 'bad' ? 'bad' : 'faint'} numberOfLines={2} style={{ marginTop: 4, fontWeight: '400' }}>{note}</Txt>
    </>
  );
  const frame = { flexGrow: 1, flexBasis: four ? 180 : '44%', minWidth: 0 } as const;
  if (!onPress) return <Card style={[frame, { padding: phone ? 14 : 18 }]}>{body}</Card>;
  return (
    <Press
      onPress={onPress}
      accessibilityLabel={`${label}: ${value ?? 'loading'}. ${note}`}
      style={({ hovered }) => [frame, { backgroundColor: c.surface, borderRadius: radius.lg, borderWidth: 1, borderColor: hovered ? c.borderStrong : c.border, padding: phone ? 14 : 18, boxShadow: c.shadow }]}
    >
      {body}
    </Press>
  );
}

function MeetingRow({ meeting, now, first }: { meeting: Meeting; now: number; first: boolean }) {
  const { c } = useTheme();
  const { byId } = useCatalog();
  const start = meeting.allDay ? plainDate(meeting.start) : new Date(meeting.start);
  const running = !meeting.allDay && start.getTime() <= now;
  const minutes = Math.round((start.getTime() - now) / 60_000);
  const when = meeting.allDay ? 'All day' : running ? 'Now' : minutes < 60 ? `In ${Math.max(1, minutes)} min` : clock(start);
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 9, borderTopWidth: first ? 0 : 1, borderColor: c.border }}>
      <View style={{ width: 70 }}>
        <Txt v="small" tone={running ? 'good' : 'text'} style={{ fontWeight: '600' }}>{when}</Txt>
        <Txt v="caption" tone="faint" numberOfLines={1} style={{ fontWeight: '400' }}>{dayName(start)}</Txt>
      </View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Txt v="strong" numberOfLines={1}>{meeting.title}</Txt>
        <View style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
          <Txt v="caption" tone="faint" numberOfLines={1} style={{ fontWeight: '400', flexShrink: 1 }}>
            {meeting.location || (meeting.signal && byId[meeting.signal]?.name) || ''}
          </Txt>
        </View>
      </View>
      {meeting.joinUrl ? (
        <Button small variant={running || minutes <= 15 ? 'primary' : 'secondary'} icon="video" title="Join" label={`Join ${meeting.title}`} onPress={() => openUrl(meeting.joinUrl)} />
      ) : meeting.signal ? (
        <SignalLogo signal={meeting.signal} size={28} />
      ) : null}
    </View>
  );
}

function HealthRow({ signal, label, last }: { signal: SignalMeta; label: ReturnType<typeof statusOf>; last: string | null }) {
  const { c } = useTheme();
  const color = { good: c.goodDot, warn: c.warnDot, bad: c.badDot, idle: c.borderStrong }[label.tone];
  return (
    <View style={{ flexDirection: 'row', alignItems: 'center', gap: 10 }}>
      <SignalLogo signal={signal.id} size={28} faded={label.tone === 'idle'} />
      <Txt v="small" numberOfLines={1} style={{ flex: 1, fontWeight: '500' }}>{signal.name}</Txt>
      <Txt v="caption" tone={label.tone === 'bad' ? 'bad' : 'faint'} numberOfLines={1} style={{ fontWeight: '400' }}>{label.tone === 'good' ? last ?? 'Listening' : label.label}</Txt>
      <Dot color={color} />
    </View>
  );
}

function Welcome({ onPress }: { onPress: () => void }) {
  const { phone } = useLayout();
  const { signals } = useCatalog();
  return (
    <Card style={{ marginBottom: 16, padding: phone ? 18 : 24, flexDirection: phone ? 'column' : 'row', alignItems: phone ? 'flex-start' : 'center', gap: 18 }}>
      <View style={{ flex: phone ? undefined : 1 }}>
        <Txt v="heading" style={{ fontSize: 17, lineHeight: 24 }}>Connect your first signal</Txt>
        <Txt tone="muted" style={{ marginTop: 4 }}>Sign in to the apps you already use. New messages, emails, calls and events then arrive here by themselves.</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 8, marginTop: 14 }}>{signals.map((s) => <SignalLogo key={s.id} signal={s.id} size={34} />)}</View>
      </View>
      <Button title="Choose a signal" icon="plug" onPress={onPress} />
    </Card>
  );
}
