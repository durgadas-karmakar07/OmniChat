import type { ReactNode } from "react";

import { Icon } from "@/components/icons";

/** Shows the first items of a list, and the others only when someone wants to see them. */
export function ShortList({ what, children }: { what: string; children: ReactNode[] }) {
  // One more line for a single item would not save any space.
  const count = children.length > 6 ? 5 : children.length;
  if (count === 0) return null;
  return (
    <>
      <ul className="mt-2">{children.slice(0, count)}</ul>
      {children.length > count && (
        <details>
          <summary className="button-text -ml-3">
            {children.length - count} more {what}
            <Icon name="down" />
          </summary>
          <ul>{children.slice(count)}</ul>
        </details>
      )}
    </>
  );
}
