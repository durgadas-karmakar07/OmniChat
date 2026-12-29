/** Talks to the OmniChat backend. */

import type { ProviderId } from "@/lib/providers";

export type Model = {
  id: string;
  name: string;
};

/** A request that failed. The code says why, so the screen can explain it. */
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

/**
 * Start the backend if it is asleep.
 *
 * A free host stops a server that nobody uses, and needs about a minute to start it again.
 * Calling this when the page opens makes use of the time people need to find their key.
 */
export async function wakeServer(): Promise<void> {
  try {
    await fetch(`${getApiUrl()}/health`);
  } catch {
    // The first real request will tell the visitor what is wrong.
  }
}

/** Send a request with the user's key. Every way it can fail becomes an ApiError. */
export async function callApi(path: string, key: string, init?: RequestInit): Promise<Response> {
  const url = getApiUrl() + path;
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: { ...init?.headers, "X-Provider-Key": key },
    });
  } catch {
    // fetch fails only when no reply came back, for example when the backend is not running.
    throw new ApiError("server_unreachable");
  }

  if (!response.ok) {
    const problem = await response.json().catch(() => null);
    throw new ApiError(problem?.detail?.code ?? "provider_error", problem?.detail?.message);
  }
  return response;
}

/** List the chat models that a key can use. This also proves that the key works. */
export async function fetchModels(provider: ProviderId, key: string): Promise<Model[]> {
  const response = await callApi(`/api/models?provider=${provider}`, key);
  return response.json();
}

/** Say in plain words what went wrong and what to do about it. */
export function explainProblem(code: string, company: string): string {
  switch (code) {
    case "no_server":
      return "This website isn't connected to an OmniChat server yet, so it can't use your key.";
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
      return `This key has reached its ${company} limit for now. Wait a minute, then try again.`;
    case "bad_request":
      return `${company} couldn't process this chat. It may be too long for the model. Try another model, or start a new chat.`;
    case "interrupted":
      return "The connection dropped before the answer was finished.";
    default:
      return `${company} had a problem and couldn't finish this answer. Try again in a moment.`;
  }
}
