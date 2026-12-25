// In simple words: The shape of one call that the Android phone gives us.

export type CallLogModuleEvents = {
  onCallLogChanged: (params: { at: number }) => void;
};

/** Android CallLog.Calls.TYPE: 1 incoming, 2 outgoing, 3 missed, 4 voicemail, 5 rejected, 6 blocked */
export type CallEntry = {
  id: string;
  number: string | null;
  name: string | null;
  type: number;
  date: number; // epoch ms
  duration: number; // seconds
};
