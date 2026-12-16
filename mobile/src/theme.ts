export const colors = {
  bg: '#0B1020',
  card: '#141A2E',
  cardAlt: '#1B2340',
  border: '#26304F',
  text: '#E5E7EB',
  muted: '#9CA3AF',
  faint: '#6B7280',
  accent: '#818CF8',
  accentStrong: '#6366F1',
  green: '#22C55E',
  yellow: '#F59E0B',
  red: '#EF4444',
};

export const categoryColor: Record<string, string> = {
  messaging: '#A78BFA',
  email: '#38BDF8',
  voice: '#F472B6',
  calendar: '#34D399',
};

export const statusColor: Record<string, string> = {
  connected: colors.green,
  pending: colors.yellow,
  error: colors.red,
  disconnected: colors.faint,
};

export const radius = 14;
