// In simple words: The frame of the login and register pages.

import { Redirect, Stack } from 'expo-router';

import { useAuth } from '@/lib/auth';
import { useTheme } from '@/theme';

export default function AuthLayout() {
  const { user, loading } = useAuth();
  const { c } = useTheme();
  if (!loading && user) return <Redirect href="/overview" />;
  return <Stack screenOptions={{ headerShown: false, animation: 'fade', contentStyle: { backgroundColor: c.bg } }} />;
}
