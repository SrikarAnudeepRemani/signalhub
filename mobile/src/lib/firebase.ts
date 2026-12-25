// In simple words: Starts Firebase, which we use for the login and for live data from Firestore.

import { getApp, getApps, initializeApp } from 'firebase/app';
import { getFirestore, initializeFirestore } from 'firebase/firestore';

import { config, isConfigured } from './config';
import { createAuth } from './firebaseAuth';

const app = getApps().length
  ? getApp()
  : initializeApp(isConfigured ? config.firebase : { apiKey: 'not-configured', projectId: 'not-configured', appId: 'x' });

export const auth = createAuth(app);

export const db = (() => {
  try {
    // long-polling auto-detection keeps Firestore listeners reliable on React Native networks
    return initializeFirestore(app, { experimentalAutoDetectLongPolling: true });
  } catch {
    return getFirestore(app);
  }
})();
