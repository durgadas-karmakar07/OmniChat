/** Reads an answer from the backend while it is being written. */

import { ApiError, callApi } from "@/lib/api";
import type { ProviderId } from "@/lib/providers";

/** A question, in the shape the API expects. The server knows the rest of the chat. */
export type Question = {
  conversation_id: string;
  question_id: string;
  /** It can be empty if something is attached. */
  question: string;
  attachment_ids: string[];
  /** True if the question was sent before with another text. */
  is_edit: boolean;
  /**
   * The questions below a changed one that this tab shows. The server removes only these. If it
   * has others, it changes nothing and answers "chat_changed".
   */
  later_question_ids: string[];
  provider: ProviderId;
  model: string;
  model_name: string;
};

/** The tokens of an answer, and what they cost. */
export type Usage = {
  input: number;
  output: number;
  /** Null if the price of the model is unknown. */
  cost_usd: number | null;
  /** True if the company sent no numbers, so that the server counted the tokens itself. */
  estimated: boolean;
};

export type AnswerEvent =
  | { type: "token"; text: string }
  | ({ type: "usage" } & Usage)
  | {
      type: "done";
      reason: "finished" | "cut_off" | "refused";
      /** The company's explanation, when it refused and gave one. */
      message: string;
      /** The model that took over from the chosen one, if any. */
      answered_by: string | null;
    };

/**
 * Ask a question and report the answer piece by piece.
 *
 * Resolves after the "done" event. Throws an ApiError when the answer fails.
 */
export async function streamChat(
  question: Question,
  key: string,
  onEvent: (event: AnswerEvent) => void,
  signal: AbortSignal,
): Promise<void> {
  const response = await callApi("/api/chat/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(question),
    key,
    signal,
  });

  const reader = response.body!.getReader();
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
      const event: AnswerEvent | { type: "error"; code: string; message: string } = JSON.parse(
        piece.slice("data: ".length),
      );

      if (event.type === "error") throw new ApiError(event.code, event.message);
      onEvent(event);
      if (event.type === "done") return;
    }
  }

  // The connection closed without a "done" event, so the answer is incomplete.
  throw new ApiError("interrupted");
}
