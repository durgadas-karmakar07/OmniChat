/** Goes through XML of any length, piece by piece. */

import { ApiError } from "@/lib/api";

export type Tag = {
  /** The name without its prefix, for example "p" for <w:p>. */
  name: string;
  /** True for </p>. */
  isEnd: boolean;
  /** True for <p/>, which has no end tag. */
  isEmpty: boolean;
  get: (attribute: string) => string | undefined;
};

type Visitor = {
  onTag: (tag: Tag) => void;
  onText?: (text: string) => void;
  /** Once this is true, the rest is not read any more. */
  isDone?: () => boolean;
};

/** Shared by all parts of a file, because many parts can be too much together. */
export type Limits = {
  /** How much may still be unpacked. */
  bytesLeft: number;
  /** False if nobody waits for the text any more. */
  isWanted: () => boolean;
};

const LONGEST_TAG = 1_000_000;

const COMMENT = "<!--[^]*?-->";
const DATA = "<!\\[CDATA\\[([^]*?)\\]\\]>";
const TAG = `<(?!!--|!\\[CDATA)((?:"[^"]*"|'[^']*'|[^"'>])*)>`;
const TEXT = "[^<&]+|&#?\\w+;";

const ENTITIES: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'" };

function toPlain(text: string): string {
  return text.replace(/&(#x?)?(\w+);/gi, (whole, mark, name) => {
    if (!mark) return ENTITIES[name] ?? whole;
    const code = parseInt(name, mark === "#" ? 10 : 16);
    return code <= 0x10ffff ? String.fromCodePoint(code) : "";
  });
}

function toTag(inside: string): Tag {
  return {
    name: inside.match(/^\/?(?:[^\s:/>]*:)?([^\s/>]*)/)![1],
    isEnd: inside.startsWith("/"),
    isEmpty: inside.endsWith("/"),
    get: (attribute) => {
      const match = ` ${inside}`.match(new RegExp(`\\s${attribute}\\s*=\\s*(?:"([^"]*)"|'([^']*)')`));
      return match ? toPlain(match[1] ?? match[2]) : undefined;
    },
  };
}

/**
 * Report every tag and text in the order of the document. Returns false if the limit was
 * reached before the end.
 *
 * DOMParser would need all of the XML at once, and the page would stand still meanwhile. This
 * way a huge file costs no more than the part of it that is needed.
 */
export async function scanXml(
  stream: ReadableStream<Uint8Array>,
  visitor: Visitor,
  limits: Limits,
): Promise<boolean> {
  const { onTag, onText, isDone } = visitor;
  const token = new RegExp(`${COMMENT}|${DATA}|${TAG}|${TEXT}`, "y");
  const decoder = new TextDecoder();
  const reader = stream.getReader();
  let rest = "";
  let lastPause = performance.now();

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) return true;
      // Who removed a file never sees this problem. It only makes room for the next one.
      if (!limits.isWanted()) throw new ApiError("interrupted");
      limits.bytesLeft -= value.length;
      if (limits.bytesLeft < 0) return false;
      rest += decoder.decode(value, { stream: true });

      let at = 0;
      while (at < rest.length) {
        token.lastIndex = at;
        const match = token.exec(rest);
        if (match) {
          const [whole, data, tag] = match;
          if (tag !== undefined) onTag(toTag(tag));
          else if (!whole.startsWith("<!--")) onText?.(data ?? toPlain(whole));
          if (isDone?.()) return true;
          at += whole.length;
        } else if (rest[at] === "&" && rest.length - at > 20) {
          // Not the start of something longer, just a sign that should have been written as &amp;
          onText?.("&");
          at++;
        } else {
          // The next piece brings the end of this tag.
          break;
        }
      }
      rest = rest.slice(at);
      if (rest.length > LONGEST_TAG) throw new ApiError("file_broken");

      // Let the page breathe, so that it reacts while a long file is read.
      if (performance.now() - lastPause > 30) {
        await new Promise((resolve) => setTimeout(resolve));
        lastPause = performance.now();
      }
    }
  } finally {
    reader.cancel().catch(() => {});
  }
}
