/** Makes photos small before they are sent, and loads those that were sent. */

import { ApiError, callApi } from "@/lib/api";

/** Models look at photos in about this size. Larger ones only cost more. */
const LONGEST_SIDE = 1568;
const MAX_BYTES = 1_500_000;
const JPEG_START = "data:image/jpeg;base64,";

/**
 * Turn a picture of any kind into a JPEG of a sensible size, as a data address.
 *
 * Drawing it again also leaves behind what a camera hides in a photo, such as the place where it
 * was taken.
 */
export async function shrinkPhoto(file: File): Promise<string> {
  // This turns a photo the right way up, as the camera noted it.
  const picture = await createImageBitmap(file).catch(() => {
    throw new ApiError("photo_not_readable");
  });
  const scale = Math.min(1, LONGEST_SIDE / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));

  const pen = canvas.getContext("2d")!;
  // A JPEG can't be transparent. Without this, those parts would turn black.
  pen.fillStyle = "white";
  pen.fillRect(0, 0, canvas.width, canvas.height);
  pen.imageSmoothingQuality = "high";
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
  picture.close();

  for (const quality of [0.88, 0.75, 0.6, 0.4]) {
    const address = canvas.toDataURL("image/jpeg", quality);
    // Four letters hold three bytes.
    if (address.startsWith(JPEG_START) && (address.length * 3) / 4 < MAX_BYTES) return address;
  }
  throw new ApiError("photo_not_readable");
}

/** The part of a data address that the server wants. */
export const toBase64 = (address: string) => address.slice(JPEG_START.length);

/** Photos that were shown in this tab, by their id, so that each is loaded only once. */
const loaded = new Map<string, Promise<string>>();

export function rememberPhoto(id: string, address: string) {
  loaded.set(id, Promise.resolve(address));
}

/** Get a photo that was sent. An <img> can't do this itself, because it sends no sign-in. */
export function loadPhoto(id: string): Promise<string> {
  const known = loaded.get(id);
  if (known) return known;

  const photo = callApi(`/api/attachments/${id}/photo`)
    .then((response) => response.blob())
    .then(toDataAddress);
  loaded.set(id, photo);
  // The next try should ask the server again.
  photo.catch(() => loaded.delete(id));
  return photo;
}

function toDataAddress(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}
