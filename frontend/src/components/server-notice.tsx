"use client";

import { useServerIsStarting } from "@/lib/api";

/** Explains the wait while a server that was asleep starts. Otherwise it shows nothing. */
export function ServerNotice() {
  const isStarting = useServerIsStarting();
  return (
    <div role="status">
      {isStarting && (
        <p className="notice">The OmniChat server was asleep and is starting now. This can take a minute or two.</p>
      )}
    </div>
  );
}
