// In simple words: The website version of deviceStore.ts. A browser has no Keychain, so it uses the browser's
// own storage.

// Web fallback (expo-secure-store is native-only). Device tokens are not used on web.
export const deviceStore = {
  get: async (key: string) => {
    try {
      return localStorage.getItem(key);
    } catch {
      return null;
    }
  },
  set: async (key: string, value: string) => {
    try {
      localStorage.setItem(key, value);
    } catch {}
  },
  del: async (key: string) => {
    try {
      localStorage.removeItem(key);
    } catch {}
  },
};
