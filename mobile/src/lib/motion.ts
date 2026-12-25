// In simple words: Checks if the user asked their device for less movement. If so, we turn animations off.

import { useEffect, useState } from 'react';
import { AccessibilityInfo } from 'react-native';

/** True when the person asked their device for less movement. */
export function useReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let mounted = true;
    AccessibilityInfo.isReduceMotionEnabled().then((v) => mounted && setReduced(v), () => {});
    const sub = AccessibilityInfo.addEventListener('reduceMotionChanged', setReduced);
    return () => {
      mounted = false;
      sub?.remove?.();
    };
  }, []);
  return reduced;
}
