// In simple words: Saves the phone's key safely, in the iOS Keychain or the Android Keystore.

// Native: device token lives in the iOS Keychain / Android Keystore.
import * as SecureStore from 'expo-secure-store';

export const deviceStore = {
  get: (key: string) => SecureStore.getItemAsync(key),
  set: (key: string, value: string) => SecureStore.setItemAsync(key, value),
  del: (key: string) => SecureStore.deleteItemAsync(key),
};
