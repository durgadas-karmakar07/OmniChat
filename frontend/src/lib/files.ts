/** Turns files into text. The file itself never leaves the browser. */

import { ApiError } from "@/lib/api";
import { readOffice } from "@/lib/office";
import { readPdf } from "@/lib/pdf";
import { decode, MAX_LETTERS, tidy, type ReadText } from "@/lib/text";

const MAX_FILE_SIZE = 50_000_000;

const startsWith = (bytes: Uint8Array, ...start: number[]) => start.every((byte, index) => bytes[index] === byte);

/**
 * Get the text of a file. What it is shows in its first bytes, because names can be wrong.
 * Reading can stop early once the file isn't wanted any more.
 */
export async function readFile(file: File, isWanted: () => boolean): Promise<ReadText> {
  if (file.size > MAX_FILE_SIZE) throw new ApiError("file_too_large");
  const start = new Uint8Array(await file.slice(0, 1024).arrayBuffer());

  let result: ReadText;
  if (isPdf(start)) result = tidy(await readPdf(await file.arrayBuffer()));
  else if (startsWith(start, 0x50, 0x4b)) result = await readOffice(file, isWanted);
  // Office files from before 2007, and new ones that are locked with a password.
  else if (startsWith(start, 0xd0, 0xcf, 0x11, 0xe0)) throw new ApiError("file_old_or_locked");
  else result = await readPlainText(file);

  if (!result.text) throw new ApiError("file_empty");
  return result;
}

/** A PDF may have a few other bytes before its mark. */
export function isPdf(start: Uint8Array): boolean {
  return new TextDecoder("latin1").decode(start.subarray(0, 1024)).includes("%PDF-");
}

async function readPlainText(file: File): Promise<ReadText> {
  // No letter needs more than 4 bytes, so the rest of a long file is not even loaded.
  const part = file.slice(0, 4 * MAX_LETTERS + 4);
  const text = decode(new Uint8Array(await part.arrayBuffer()));
  if (!isText(text)) throw new ApiError("file_not_readable");
  return tidy(text, part.size < file.size);
}

/** Pictures, sounds and programs also turn into letters, but into many without any meaning. */
function isText(text: string): boolean {
  const strange = text.match(/[\0-\x08\x0e-\x1a\x1c-\x1f\x7f-\x84\x86-\x9f\ufffd]/g)?.length ?? 0;
  return strange <= text.length / 200;
}
