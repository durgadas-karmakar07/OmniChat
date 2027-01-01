/** What all readers of files and pages share: how much text is kept, and its clean form. */

/** The server takes this many letters of one file or page. That is a book of about 70 pages. */
export const MAX_LETTERS = 200_000;

export type ReadText = {
  text: string;
  /** True if only the first part was read. */
  isCut: boolean;
};

/** Remove what is of no use to a model, and cut the text if it is too long. */
export function tidy(text: string, isCut = false): ReadText {
  const clean = text
    .replace(/\r\n?/g, "\n")
    // Control characters have no meaning in a text, and a database refuses some of them.
    .replace(/[\0-\x08\x0b\x0c\x0e-\x1f\x7f]/g, "")
    .split("\n")
    .map((line) => line.trimEnd())
    .join("\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  return {
    // The cut can go through the middle of an emoji. This repairs the half that is left.
    text: clean.slice(0, MAX_LETTERS).toWellFormed(),
    isCut: isCut || clean.length > MAX_LETTERS,
  };
}

/** Turn bytes into text, also if an old program wrote them. */
export function decode(bytes: Uint8Array, charset?: string): string {
  const name = charset ?? findCharset(bytes);
  try {
    return new TextDecoder(name).decode(bytes, { stream: true });
  } catch {
    // The browser doesn't know this name, or a page gave a wrong one.
    return new TextDecoder(findCharset(bytes)).decode(bytes, { stream: true });
  }
}

function findCharset(bytes: Uint8Array): string {
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return "utf-16le";
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return "utf-16be";

  // Without a mark at the start, UTF-16 shows by its zeros: every second byte of English text.
  const zeros = [0, 0];
  const start = bytes.subarray(0, 4000);
  start.forEach((byte, index) => {
    if (byte === 0) zeros[index % 2]++;
  });
  const many = start.length / 5;
  if (zeros[1] > many && zeros[0] === 0) return "utf-16le";
  if (zeros[0] > many && zeros[1] === 0) return "utf-16be";

  try {
    // The bytes can end in the middle of a letter. "stream" keeps that from being a mistake.
    new TextDecoder("utf-8", { fatal: true }).decode(bytes, { stream: true });
    return "utf-8";
  } catch {
    return "windows-1252";
  }
}
