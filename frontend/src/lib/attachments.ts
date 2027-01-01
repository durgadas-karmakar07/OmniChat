/** Photos, files and links that are added to the next question. */

import { ApiError, callApi } from "@/lib/api";
import { isPdf, readFile } from "@/lib/files";
import { readPage } from "@/lib/page";
import { readPdf } from "@/lib/pdf";
import { rememberPhoto, shrinkPhoto, toBase64 } from "@/lib/photos";
import { createStore } from "@/lib/store";
import { decode, tidy, type ReadText } from "@/lib/text";

type Kind = "photo" | "file" | "link";

/** Something that belongs to a question, as the server knows it. Its text stays there. */
export type Attachment = {
  id: string;
  kind: Kind;
  name: string;
  /** Only links have one. */
  address: string | null;
  /** True if only the first part was read, because the rest was too long. */
  is_cut: boolean;
};

/** Something that waits in the message box. */
export type Draft = {
  /** Made up here, because the server only gives it an id when it has been read. */
  key: string;
  kind: Kind;
  name: string;
  /** The small photo as a data address. */
  picture?: string;
  /** Missing while it is being read and sent to the server. */
  saved?: Attachment;
};

/** Something that could not be added. The code says why. */
export type Refusal = { key: string; name: string; code: string };

type Drafts = { all: Draft[]; refusals: Refusal[] };

/** What the server wants to know about a new attachment. */
type Content = { name: string; address?: string; text?: string; photo?: string; is_cut?: boolean };

/** The server takes this many for one question. */
const MAX_ATTACHMENTS = 10;
const MAX_NAME_LETTERS = 300;

const store = createStore<Drafts>(() => ({ all: [], refusals: [] }));

export const useDrafts = store.useValue;

/** Files are read one after the other, so that ten large photos don't need their memory at once. */
let queue = Promise.resolve();

/** Add files that the user chose, dropped or pasted. Pictures among them become photos. */
export function addFiles(files: Iterable<File>) {
  clearRefusals();
  for (const file of files) {
    const kind = file.type.startsWith("image/") && file.type !== "image/svg+xml" ? "photo" : "file";
    const key = addDraft(kind, file.name);
    if (key) queue = queue.then(() => finish(key, () => (kind === "photo" ? readPhoto(key, file) : readText(key, file))));
  }
}

/** Add a web page. The server gets it, because a browser may not read the pages of others. */
export function addLink(address: string) {
  clearRefusals();
  const key = addDraft("link", new URL(address).hostname);
  if (key) void finish(key, () => readLink(address));
}

/**
 * Complete what someone typed to a web address, or return undefined if it can't be one.
 * People leave out the "https://", as they do in the address bar.
 */
export function toWebAddress(text: string): string | undefined {
  const typed = text.trim();
  const address = /^[a-z][a-z\d+.-]*:\/\//i.test(typed) ? typed : `https://${typed}`;
  if (/\s/.test(typed) || !URL.canParse(address)) return undefined;
  const { protocol, hostname, href } = new URL(address);
  return /^https?:$/.test(protocol) && hostname.includes(".") ? href : undefined;
}

export function removeDraft(key: string) {
  const { all } = store.get();
  const draft = all.find((draft) => draft.key === key);
  change({ all: all.filter((draft) => draft.key !== key) });
  if (draft?.saved) forget(draft.saved);
}

export function clearRefusals() {
  if (store.get().refusals.length > 0) change({ refusals: [] });
}

/** Empty the message box, and return what was in it, for the question that is being sent. */
export function takeDrafts(): Attachment[] {
  const { all } = store.get();
  store.set({ all: [], refusals: [] });
  return all.flatMap(({ saved, picture }) => {
    if (saved && picture) rememberPhoto(saved.id, picture);
    return saved ?? [];
  });
}

function change(part: Partial<Drafts>) {
  store.set({ ...store.get(), ...part });
}

function changeDraft(key: string, part: Partial<Draft>) {
  change({ all: store.get().all.map((draft) => (draft.key === key ? { ...draft, ...part } : draft)) });
}

const isWanted = (key: string) => store.get().all.some((draft) => draft.key === key);

/** Show a new one in the message box. Returns its key, or nothing if there are too many. */
function addDraft(kind: Kind, name: string): string | undefined {
  const key = crypto.randomUUID();
  const { all, refusals } = store.get();
  if (all.length < MAX_ATTACHMENTS) {
    change({ all: [...all, { key, kind, name }] });
    return key;
  }
  // One sentence is enough, however many there were.
  if (!refusals.some(({ code }) => code === "too_many")) {
    change({ refusals: [...refusals, { key, name: "", code: "too_many" }] });
  }
}

/** Read something and keep it on the server, or say why that didn't work. */
async function finish(key: string, read: () => Promise<Content>) {
  // It may have been removed while it waited for the others.
  const draft = store.get().all.find((draft) => draft.key === key);
  if (!draft) return;
  try {
    const content = await read();
    if (!isWanted(key)) return;

    const name = content.name.slice(0, MAX_NAME_LETTERS).toWellFormed();
    const response = await callApi("/api/attachments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: draft.kind, ...content, name }),
    });
    const saved: Attachment = await response.json();

    if (isWanted(key)) changeDraft(key, { name: saved.name, saved });
    else forget(saved);
  } catch (error) {
    if (!isWanted(key)) return;
    const code = error instanceof ApiError ? error.code : "file_broken";
    const { all, refusals } = store.get();
    change({
      all: all.filter((draft) => draft.key !== key),
      refusals: [...refusals, { key, name: draft.name, code }],
    });
  }
}

/** Delete it on the server too. If that fails, the server does it by itself a day later. */
function forget({ id }: Attachment) {
  callApi(`/api/attachments/${id}`, { method: "DELETE" }).catch(() => {});
}

async function readPhoto(key: string, file: File): Promise<Content> {
  const picture = await shrinkPhoto(file);
  changeDraft(key, { picture });
  return { name: file.name || "Photo", photo: toBase64(picture) };
}

async function readText(key: string, file: File): Promise<Content> {
  const { text, isCut } = await readFile(file, () => isWanted(key));
  return { name: file.name || "File", text, is_cut: isCut };
}

async function readLink(typedAddress: string): Promise<Content> {
  const response = await callApi("/api/links", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ address: typedAddress }),
  });
  const data = await response.arrayBuffer();
  // Links can lead somewhere else. The text comes from the page where this one ended.
  const address = response.headers.get("X-Page-Address") ?? typedAddress;
  const { title, text, isCut } = await readLinkedPage(data, response.headers.get("X-Page-Type") ?? "");
  if (!text) throw new ApiError("link_empty");
  return { name: title || toName(address), address, text, is_cut: isCut };
}

/** A PDF or a text file has no title. Then the name of the file says the most. */
function toName(address: string): string {
  const { hostname, pathname } = new URL(address);
  const file = pathname.split("/").pop() ?? "";
  try {
    return decodeURIComponent(file) || hostname;
  } catch {
    // A percent sign that doesn't stand for anything.
    return file;
  }
}

async function readLinkedPage(data: ArrayBuffer, type: string): Promise<ReadText & { title: string }> {
  const bytes = new Uint8Array(data);
  const charset = type.match(/charset\s*=\s*"?([\w-]+)/i)?.[1];

  if (isPdf(bytes)) return { title: "", ...tidy(await readPdf(data)) };
  if (type.includes("html")) {
    const { title, text } = readPage(bytes, charset);
    return { title, ...tidy(text) };
  }
  return { title: "", ...tidy(decode(bytes, charset)) };
}
