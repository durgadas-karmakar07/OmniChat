/** The name and the photo of the user: their own choice, or else those of their account. */

import type { User } from "firebase/auth";

import { ApiError, callApi } from "@/lib/api";
import { createStore } from "@/lib/store";

/** What the user chose. Null means that the one from the account counts. */
type Choices = {
  name: string | null;
  /** A small square JPEG as a data address. */
  photo: string | null;
};

export type Profile = {
  name: string;
  /** Without one, the page shows the first letter of the name. */
  photo?: string;
  hasOwnPhoto: boolean;
};

/** The width and the height of a photo, in pixels. */
const PHOTO_SIZE = 256;

const store = createStore<Choices | undefined>(() => undefined);

/** Ask the server for the choices. Until they arrive, or if they never do, the account counts. */
export async function loadProfile() {
  await fetchChoices().catch(() => {});
}

async function fetchChoices() {
  if (store.get()) return;
  const response = await callApi("/api/profile");
  const choices: Choices = await response.json();
  // Something that was changed in the meantime is newer.
  if (!store.get()) store.set(choices);
}

export async function changeProfile(changes: Partial<Choices>) {
  // An older server has no profiles. Asking for one says so, while a browser doesn't even send a
  // change there, and that looks as if the server were out of reach.
  await fetchChoices();
  const response = await callApi("/api/profile", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
  store.set(await response.json());
}

export function useProfile(user: User): Profile {
  const choices = store.useValue();
  return {
    name: choices?.name ?? getAccountName(user),
    photo: choices?.photo ?? getAccountPhoto(user),
    hasOwnPhoto: Boolean(choices?.photo),
  };
}

/** The name that Google knows, or one made from the email address. */
export function getAccountName({ displayName, providerData, email }: User): string {
  const name = displayName ?? providerData.find((account) => account.displayName)?.displayName;
  return name?.trim() || makeName(email ?? "") || "You";
}

/** Turn asha.rao92@example.com into Asha Rao. */
function makeName(email: string): string {
  const beforeAt = email.split("@")[0];
  const words = beforeAt.replace(/\d+$/, "").split(/[._+-]+/).filter(Boolean);
  // Some addresses are nothing but a number.
  if (words.length === 0) return beforeAt;
  return words.map((word) => word[0].toUpperCase() + word.slice(1)).join(" ");
}

function getAccountPhoto({ photoURL, providerData }: User): string | undefined {
  const address = photoURL ?? providerData.find((account) => account.photoURL)?.photoURL;
  // Google's addresses end with the size, which is 96 pixels at first. That is too few for a sharp one.
  return address?.replace(/=s96-c$/, `=s${PHOTO_SIZE}-c`);
}

/** Cut the middle of a picture out as a small square. Everything outside never leaves the browser. */
export async function cutPhoto(file: File): Promise<string> {
  // This turns a photo the right way up, as the camera noted it.
  const picture = await createImageBitmap(file).catch(() => {
    throw new ApiError("photo_not_readable");
  });
  const canvas = document.createElement("canvas");
  canvas.width = PHOTO_SIZE;
  canvas.height = PHOTO_SIZE;

  const pen = canvas.getContext("2d")!;
  // A JPEG can't be transparent. Without this, those parts would turn black.
  pen.fillStyle = "white";
  pen.fillRect(0, 0, PHOTO_SIZE, PHOTO_SIZE);
  pen.imageSmoothingQuality = "high";
  const side = Math.min(picture.width, picture.height);
  const left = (picture.width - side) / 2;
  const top = (picture.height - side) / 2;
  pen.drawImage(picture, left, top, side, side, 0, 0, PHOTO_SIZE, PHOTO_SIZE);
  picture.close();
  return canvas.toDataURL("image/jpeg", 0.88);
}
