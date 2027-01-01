/** Reads single parts of a zip archive, which is what Word, Excel and PowerPoint files are. */

import { ApiError } from "@/lib/api";

/** The parts of an archive by their name. Nothing is unpacked before someone reads a part. */
export type Zip = Map<string, () => Promise<ReadableStream<Uint8Array>>>;

const END_MARK = 0x06054b50;
const ENTRY_MARK = 0x02014b50;
const END_LENGTH = 22;
const LONGEST_COMMENT = 65_535;

const broken = () => new ApiError("file_broken");

async function view(file: Blob, start: number, end?: number): Promise<DataView> {
  return new DataView(await file.slice(start, end).arrayBuffer());
}

/** Read the list of contents, which is at the end of an archive. */
export async function openZip(file: Blob): Promise<Zip> {
  const tail = await view(file, Math.max(0, file.size - END_LENGTH - LONGEST_COMMENT));
  let end = tail.byteLength - END_LENGTH;
  while (end >= 0 && tail.getUint32(end, true) !== END_MARK) end--;
  if (end < 0) throw broken();

  const length = tail.getUint32(end + 12, true);
  const start = tail.getUint32(end + 16, true);
  const list = await view(file, start, start + length);

  const zip: Zip = new Map();
  let at = 0;
  while (at + 46 <= list.byteLength && list.getUint32(at, true) === ENTRY_MARK) {
    const isLocked = (list.getUint16(at + 8, true) & 1) === 1;
    const method = list.getUint16(at + 10, true);
    const packedSize = list.getUint32(at + 20, true);
    const nameLength = list.getUint16(at + 28, true);
    const nameBytes = new Uint8Array(list.buffer, at + 46, Math.min(nameLength, list.byteLength - at - 46));
    const place = list.getUint32(at + 42, true);

    if (isLocked) throw new ApiError("file_locked");
    zip.set(new TextDecoder().decode(nameBytes), () => unpack(file, place, packedSize, method));
    at += 46 + nameLength + list.getUint16(at + 30, true) + list.getUint16(at + 32, true);
  }
  return zip;
}

async function unpack(file: Blob, place: number, packedSize: number, method: number) {
  const header = await view(file, place, place + 30);
  if (header.byteLength < 30) throw broken();
  const start = place + 30 + header.getUint16(26, true) + header.getUint16(28, true);
  const packed = file.slice(start, start + packedSize).stream();

  const [isStored, isDeflated] = [method === 0, method === 8];
  if (isStored) return packed;
  if (isDeflated) return packed.pipeThrough(new DecompressionStream("deflate-raw"));
  throw broken();
}
