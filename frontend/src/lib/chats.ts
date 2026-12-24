/** The chats of this browser tab, and the requests that write their answers. */

import { ApiError } from "@/lib/api";
import type { ChosenModel } from "@/lib/keys";
import { createStore } from "@/lib/store";
import { streamChat, type ChatMessage } from "@/lib/stream";

/** One question together with its answer. */
export type Turn = {
  question: string;
  answer: string;
  /** The model that was asked. */
  model: ChosenModel;
  status: "writing" | "finished" | "cut_off" | "refused" | "stopped" | "failed";
  usage?: { input: number; output: number };
  /** Set when a different model than the chosen one wrote the answer. */
  answeredBy?: string;
  /** Why the answer failed. The details are the company's own words. */
  problem?: { code: string; details: string };
};

export type Chat = {
  id: string;
  title: string;
  turns: Turn[];
};

type Chats = {
  /** The newest chat comes first. */
  all: Chat[];
  /** The chat on the screen, or null for the start screen. */
  openId: string | null;
};

const STORAGE_NAME = "omnichat.chats";

const store = createStore<Chats>(() => {
  window.addEventListener("pagehide", save);

  const saved = sessionStorage.getItem(STORAGE_NAME);
  if (!saved) return { all: [], openId: null };

  // A refresh also ends the request that was writing an answer.
  const chats: Chats = JSON.parse(saved);
  for (const turn of chats.all.flatMap(({ turns }) => turns)) {
    if (turn.status === "writing") turn.status = "stopped";
  }
  return chats;
});

/** The requests that are still running, by the id of their chat. */
const requests = new Map<string, AbortController>();

export const useChats = store.useValue;

/** Keep the chats for a refresh. Doing this for every token would be slow. */
function save() {
  try {
    sessionStorage.setItem(STORAGE_NAME, JSON.stringify(store.get()));
  } catch {
    // This tab's storage is full. The chats still work, but only until a refresh.
  }
}

function changeChat(id: string, change: (chat: Chat) => Partial<Chat>) {
  const chats = store.get();
  store.set({
    ...chats,
    all: chats.all.map((chat) => (chat.id === id ? { ...chat, ...change(chat) } : chat)),
  });
}

function changeLastTurn(id: string, change: Partial<Turn>) {
  changeChat(id, ({ turns }) => ({
    turns: turns.map((turn, index) => (index === turns.length - 1 ? { ...turn, ...change } : turn)),
  }));
}

/** Show another chat, or the start screen. An answer that is being written carries on. */
export function openChat(id: string | null) {
  store.set({ ...store.get(), openId: id });
  save();
}

/** Ask a question in the open chat, or in a new one if none is open. */
export function ask(question: string, model: ChosenModel, key: string) {
  const { all, openId } = store.get();
  let chat = all.find(({ id }) => id === openId);

  if (!chat) {
    const title = question.split(/\s+/).slice(0, 6).join(" ");
    chat = { id: crypto.randomUUID(), title, turns: [] };
    store.set({ all: [chat, ...all], openId: chat.id });
  }
  void answer(chat.id, [...chat.turns, { question, answer: "", model, status: "writing" }], key);
}

/** Ask the last question of a chat again, with whichever model is chosen now. */
export function askAgain(chat: Chat, model: ChosenModel, key: string) {
  const { question } = chat.turns.at(-1)!;
  const earlier = chat.turns.slice(0, -1);
  void answer(chat.id, [...earlier, { question, answer: "", model, status: "writing" }], key);
}

export function stopAnswer(chatId: string) {
  requests.get(chatId)?.abort();
}

/** Get the answer to the last of these turns, and show it while it is being written. */
async function answer(chatId: string, turns: Turn[], key: string) {
  const { model } = turns.at(-1)!;
  const request = new AbortController();
  requests.set(chatId, request);
  changeChat(chatId, () => ({ turns }));
  save();

  let text = "";
  try {
    await streamChat(
      { provider: model.provider, model: model.id, messages: toMessages(turns) },
      key,
      (event) => {
        if (event.type === "token") {
          text += event.text;
          changeLastTurn(chatId, { answer: withoutThinking(text) });
        } else if (event.type === "usage") {
          changeLastTurn(chatId, { usage: { input: event.input, output: event.output } });
        } else if (event.reason === "refused") {
          // What was written before the refusal is incomplete and should not be used.
          const problem = { code: "refused", details: event.message };
          changeLastTurn(chatId, { status: "refused", answer: "", problem });
        } else {
          const answeredBy = event.answered_by ?? undefined;
          changeLastTurn(chatId, { status: event.reason, answeredBy });
        }
      },
      request.signal,
    );
  } catch (error) {
    if (request.signal.aborted) {
      changeLastTurn(chatId, { status: "stopped" });
    } else {
      const { code, details } = error instanceof ApiError ? error : new ApiError("interrupted");
      changeLastTurn(chatId, { status: "failed", problem: { code, details } });
    }
  } finally {
    requests.delete(chatId);
    save();
  }
}

/** The conversation in the shape the API expects. It ends with the newest question. */
function toMessages(turns: Turn[]): ChatMessage[] {
  const messages: ChatMessage[] = [];
  for (const { question, answer } of turns) {
    const previous = messages.at(-1);
    if (previous?.role === "user") {
      // The previous question never got an answer. Some models only accept questions
      // and answers in strict alternation, so the two questions become one message.
      previous.content += `\n\n${question}`;
    } else {
      messages.push({ role: "user", content: question });
    }
    if (answer) messages.push({ role: "assistant", content: answer });
  }
  return messages;
}

/** Some open models begin with their private thinking, in a <think> tag. Leave that out. */
function withoutThinking(text: string): string {
  return text.replace(/^\s*<think>[^]*?(<\/think>\s*|$)/, "");
}
