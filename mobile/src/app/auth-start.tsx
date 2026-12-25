// In simple words: The first page of the sign-in window in Teams. It sends the user on to the provider's sign-in
// page.

// Teams auth popups must start on our own domain; this page forwards to the provider's sign-in page.
import { useLocalSearchParams } from 'expo-router';
import { useEffect } from 'react';
import { Platform } from 'react-native';

import { Notice } from '@/components/Notice';
import { useCatalog } from '@/lib/catalog';

export default function AuthStart() {
  const { u } = useLocalSearchParams<{ u?: string }>();
  const { signInPages } = useCatalog();
  const allowed = !!u && signInPages.some((page) => u.startsWith(page));

  useEffect(() => {
    if (Platform.OS === 'web' && allowed && u) window.location.replace(u);
  }, [allowed, u]);

  return <Notice title={allowed ? 'Opening the sign-in page…' : 'This sign-in link is not valid'} busy={allowed} />;
}
