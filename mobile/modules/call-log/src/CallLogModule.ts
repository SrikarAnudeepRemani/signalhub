// In simple words: Connects the app to the Android code that reads the call log.

import { NativeModule, requireOptionalNativeModule } from 'expo';

import { CallEntry, CallLogModuleEvents } from './CallLog.types';

declare class CallLogModule extends NativeModule<CallLogModuleEvents> {
  hasPermission(): boolean;
  getCallsSince(sinceMs: number, limit: number): Promise<CallEntry[]>;
}

/** null on iOS / web / Expo Go (the module only exists in the Android development/preview build). */
export default requireOptionalNativeModule<CallLogModule>('CallLog');
