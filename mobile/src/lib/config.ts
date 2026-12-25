// In simple words: The app's settings, such as the address of our server. They are filled in when the app is
// built.

// EXPO_PUBLIC_* values are inlined at build time (static property access is required).
export const config = {
  apiBaseUrl: (process.env.EXPO_PUBLIC_API_BASE_URL ?? '').replace(/\/$/, ''),
  firebase: {
    apiKey: process.env.EXPO_PUBLIC_FIREBASE_API_KEY ?? '',
    authDomain: process.env.EXPO_PUBLIC_FIREBASE_AUTH_DOMAIN ?? '',
    projectId: process.env.EXPO_PUBLIC_FIREBASE_PROJECT_ID ?? '',
    appId: process.env.EXPO_PUBLIC_FIREBASE_APP_ID ?? '',
  },
};

export const isConfigured = Boolean(config.apiBaseUrl && config.firebase.apiKey && config.firebase.projectId);
