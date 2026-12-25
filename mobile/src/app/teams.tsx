// In simple words: The start page when SignalHub is opened as a tab in Microsoft Teams. After that it shows the
// same pages as the app.

// Microsoft Teams personal-tab entry point (contentUrl = https://<hosting>/teams).
// Same Expo screens as the mobile app; only the platform adapters differ (popup auth via Teams).
import { useRouter } from 'expo-router';
import { useEffect } from 'react';

import { Notice } from '@/components/Notice';
import { Mark } from '@/components/SignalLogo';
import { initTeams } from '@/lib/platform/teams';

export default function TeamsEntry() {
  const router = useRouter();

  useEffect(() => {
    initTeams().then(() => router.replace('/'));
  }, [router]);

  return <Notice art={<Mark size={64} />} title="Opening SignalHub…" busy />;
}
