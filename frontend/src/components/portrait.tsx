import { useState } from "react";

import type { Profile } from "@/lib/profile";

/** The round photo of the user, or the first letter of their name. The name is always beside it. */
export function Portrait({ profile: { name, photo }, isLarge }: { profile: Profile; isLarge?: boolean }) {
  const [brokenPhoto, setBrokenPhoto] = useState<string>();

  return (
    <span className="portrait" data-is-large={isLarge || undefined} aria-hidden="true">
      {photo && photo !== brokenPhoto ? (
        // It is tiny already, and the website has no server that could make it smaller.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={photo} alt="" referrerPolicy="no-referrer" onError={() => setBrokenPhoto(photo)} />
      ) : (
        // Not [0], because that would cut an emoji in half.
        <span className="pt-[0.3em]">{Array.from(name)[0]?.toUpperCase()}</span>
      )}
    </span>
  );
}
