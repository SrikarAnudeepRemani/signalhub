// In simple words: Opens one item in a window on top of the page.

import type { Item } from '@/lib/types';

import { ItemDetails } from './ItemDetails';
import { Sheet } from './Sheet';

/** One item in full. */
export function ItemSheet({ item, onClose }: { item: Item | null; onClose: () => void }) {
  return (
    <Sheet open={!!item} closeLabel="Close details" onClose={onClose}>
      {item ? <ItemDetails item={item} /> : null}
    </Sheet>
  );
}
