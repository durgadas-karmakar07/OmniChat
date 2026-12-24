/** Talks to the backend's streaming chat endpoint. */

const API_URL = "http://localhost:8000";

export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
};

type TokenEvent = { type: "token"; text: string };
type UsageEvent = { type: "usage"; input: number; output: number };
type ServerEvent = TokenEvent | UsageEvent | { type: "error"; code: string } | { type: "done" };

/** A request that failed. The code says why, so the screen can explain it. */
export class ChatError extends Error {
  constructor(readonly code: string) {
    super(code);
    this.name = "ChatError";
  }
}

/**
 * Ask a question and report the answer piece by piece.
 *
 * Resolves when the answer is complete. Throws a ChatError when it fails.
 */
export async function streamChat(
  body: { model: string; messages: ChatMessage[] },
  apiKey: string,
  onEvent: (event: TokenEvent | UsageEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}/api/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Provider-Key": apiKey },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    // fetch fails only when no reply came back, for example when the backend is not running.
    throw new ChatError("server_unreachable");
  }

  if (!response.ok || !response.body) {
    const problem = await response.json().catch(() => null);
    throw new ChatError(problem?.detail?.code ?? "provider_error");
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;

    // Each event ends with a blank line. The network can cut an event in half,
    // so keep the unfinished last piece until the rest of it arrives.
    buffer += decoder.decode(value, { stream: true });
    const pieces = buffer.split("\n\n");
    buffer = pieces.pop() ?? "";

    for (const piece of pieces) {
      if (!piece.startsWith("data: ")) continue;
      const event: ServerEvent = JSON.parse(piece.slice("data: ".length));

      if (event.type === "done") return;
      if (event.type === "error") throw new ChatError(event.code);
      onEvent(event);
    }
  }

  // The connection closed without a "done" event, so the answer is incomplete.
  throw new ChatError("interrupted");
}
