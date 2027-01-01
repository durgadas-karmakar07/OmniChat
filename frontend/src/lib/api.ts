/** Talks to the OmniChat backend. */

import { getToken } from "@/lib/auth";
import type { ProviderId } from "@/lib/providers";
import { createStore } from "@/lib/store";

export type Model = {
  id: string;
  name: string;
  /** Whether it can look at photos. Null or missing if nobody knows. */
  sees_photos?: boolean | null;
};

/** A request that failed, or a file that can't be read. The code says why, so the screen can explain it. */
export class ApiError extends Error {
  constructor(
    readonly code: string,
    /** What the AI company itself said about it, if anything. */
    readonly details = "",
  ) {
    super(code);
    this.name = "ApiError";
  }
}

export function toApiError(error: unknown): ApiError {
  return error instanceof ApiError ? error : new ApiError("interrupted");
}

/**
 * Find out where the backend is.
 *
 * A deployed website is told when it is built. Without that there is no guessing: on
 * any computer but the developer's, localhost is the visitor's own machine.
 */
function getApiUrl(): string {
  const address = process.env.NEXT_PUBLIC_API_URL;
  if (address) return address.replace(/\/+$/, "");
  if (window.location.hostname === "localhost") return "http://localhost:8000";
  throw new ApiError("no_server");
}

/** When the backend last replied. */
let lastReply = 0;
/** Set while someone waits for the backend, so that everyone waits for the same reply. */
let waking: Promise<void> | undefined;

const sleepStore = createStore(() => false);

/** True while a backend that was asleep is starting. The page then explains the wait. */
export const useServerIsStarting = sleepStore.useValue;

/**
 * Wait until the backend is awake.
 *
 * A free host stops a server that nobody has used for 15 minutes. The next request starts it
 * again, but until it runs, a minute or two later, the host turns all requests away.
 */
export function wakeServer(): Promise<void> {
  waking ??= waitForReply().finally(() => {
    waking = undefined;
    sleepStore.set(false);
  });
  return waking;
}

async function waitForReply() {
  // It cannot have fallen asleep since then.
  if (Date.now() - lastReply < 10 * 60_000) return;

  const url = `${getApiUrl()}/health`;
  const giveUpAt = Date.now() + 3 * 60_000;
  // A server that is awake replies much sooner than this.
  const timer = setTimeout(() => sleepStore.set(true), 2500);
  try {
    while (true) {
      const signal = AbortSignal.timeout(20_000);
      const response = await fetch(url, { cache: "no-store", signal }).catch(() => undefined);
      if (response?.ok) {
        lastReply = Date.now();
        return;
      }
      // Waiting is no use without an internet connection, or for a server on your own computer.
      const isHopeless = !navigator.onLine || url.startsWith("http://localhost:");
      if (isHopeless || Date.now() > giveUpAt) throw new ApiError("server_unreachable");
      await new Promise((resolve) => setTimeout(resolve, 3000));
    }
  } finally {
    clearTimeout(timer);
  }
}

/** Fail as soon as the signal is given, even if the promise takes longer. */
function orAbort<T>(promise: Promise<T>, signal: AbortSignal): Promise<T> {
  const aborted = new Promise<never>((_, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), { once: true });
  });
  return Promise.race([promise, aborted]);
}

type ApiRequest = RequestInit & {
  /** The key for the AI company, if this request needs one. */
  key?: string;
};

/** Send a request as the signed-in user. Every way it can fail becomes an ApiError. */
export async function callApi(path: string, { key, ...request }: ApiRequest = {}): Promise<Response> {
  await (request.signal ? orAbort(wakeServer(), request.signal) : wakeServer());

  let response: Response;
  try {
    const headers = new Headers(request.headers);
    headers.set("Authorization", `Bearer ${await getToken()}`);
    if (key) headers.set("X-Provider-Key", key);
    response = await fetch(getApiUrl() + path, { ...request, headers });
  } catch {
    // No reply came back. The next request finds out first whether the server is awake.
    lastReply = 0;
    throw new ApiError("server_unreachable");
  }

  lastReply = Date.now();
  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    // The backend gives every problem a code, except when it doesn't know an address at all.
    const code = problem?.detail?.code ?? (response.status === 404 ? "old_server" : "provider_error");
    throw new ApiError(code, problem?.detail?.message);
  }
  return response;
}

/** List the chat models that a key can use. This also proves that the key works. */
export async function fetchModels(provider: ProviderId, key: string): Promise<Model[]> {
  const response = await callApi(`/api/models?provider=${provider}`, { key });
  return response.json();
}

/** Say in plain words what went wrong and what to do about it. */
export function explainProblem(code: string, company: string): string {
  switch (code) {
    case "no_server":
      return "This website isn't connected to an OmniChat server yet, so it can't use your key.";
    case "old_server":
      return "The OmniChat server is older than this website and can't do this yet. It works as soon as the server is updated.";
    case "signed_out":
      return "The server didn't accept your sign-in. Sign out, then sign in again.";
    case "chat_not_found":
      return "This chat is gone. It was probably deleted in another tab or on another device.";
    case "chat_changed":
      return "This chat was continued in another tab or on another device. Look at what is new below, then send again.";
    case "busy":
      return "The OmniChat server has too much to do right now. Try again in a minute.";
    case "server_unreachable":
      return "The OmniChat server isn't responding. Try again in a minute. If you run OmniChat yourself, check that the backend is started.";
    case "invalid_key":
      return `${company} didn't accept this key. Check that you copied all of it and that it still exists.`;
    case "no_models":
      return `${company} accepted this key, but it can't use any chat models.`;
    case "no_credit":
      return `This ${company} account has no credit left. Add some on ${company}'s website, or switch to another model.`;
    case "not_allowed":
      return `${company} doesn't let this key use this model. Choose another model, then try again.`;
    case "model_not_found":
      return `${company} doesn't offer this model to this key. Choose another model, then try again.`;
    case "rate_limited":
      return `This key has reached one of its ${company} limits. Wait until the limit resets, or switch to another model.`;
    case "bad_request":
      return `${company} couldn't process this chat. It may be too long for the model. Try another model, or start a new chat.`;
    case "no_photos":
      return "This model can't see photos. Choose one that can, then try again.";
    case "attachment_not_found":
      return "Something that was added to this question is gone, because it wasn't sent for a day. Add it again in a new question.";
    case "too_many":
      return "A question can have at most 10 photos, files and links.";
    case "storage_full":
      return "Your chats, photos and files together have reached the limit of 50 MB. Delete a few old chats to make room.";
    case "chat_full":
      return "This chat has become too long to go on. Start a new one.";
    case "question_too_long":
      return "This question has more than 200,000 letters. Edit it and send a shorter part, or add the text as a file.";
    case "too_slow":
      return "Your connection is too slow to send this. Try again with a better one, or choose something smaller.";
    case "too_large":
      return "This is too large for the server. Try a smaller one.";
    case "photo_not_readable":
      return "This browser can't open this kind of picture. Save it as JPEG or PNG first.";
    case "pdf_without_text":
      return "This PDF has no text in it, probably because it is a scan. Add photos of its pages instead.";
    case "pdf_reader_failed":
      return "PDF files can't be read right now. Reload the page or update your browser, or copy the text into the message.";
    case "file_not_readable":
      return "This kind of file can't be read. Add a PDF, Word, Excel, PowerPoint or text file instead.";
    case "file_old_or_locked":
      return "It is locked with a password, or it was made for Office before 2007. Open it in Office, remove the password, and save it as .docx, .xlsx or .pptx.";
    case "file_locked":
      return "It is locked with a password. Remove the password first.";
    case "file_broken":
      return "The file seems to be damaged. Open it on your computer and save it again.";
    case "file_empty":
      return "There is no text in it. If it is a scan, add photos of its pages instead.";
    case "file_too_large":
      return "Files can have at most 50 MB.";
    case "bad_link":
      return "This isn't the address of a public web page. Copy it from the address bar of your browser.";
    case "link_failed":
      return "The page can't be reached, or it doesn't let others read it. Check the address, or copy its text into the message.";
    case "link_too_large":
      return "The page has more than 5 MB. Copy the part that you need into the message.";
    case "link_not_readable":
      return "There is no text at this address. Save it to your device, then add it as a photo or a file.";
    case "link_empty":
      return "The page shows its text only after signing in or in a browser. Copy the text into the message.";
    case "interrupted":
      return "The connection dropped before the answer was finished.";
    default:
      return `${company} had a problem. Try again in a moment.`;
  }
}
