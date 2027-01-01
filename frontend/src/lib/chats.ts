/** The user's chats, which the server keeps, and the requests that write new answers. */

import { callApi, toApiError, type ApiError } from "@/lib/api";
import type { ChosenModel } from "@/lib/keys";
import type { ProviderId } from "@/lib/providers";
import { createStore } from "@/lib/store";
import { streamChat, type Usage } from "@/lib/stream";

/** One question together with its answer. */
export type Turn = {
  id: string;
  question: string;
  answer: string;
  /** The model that was asked. */
  model: ChosenModel;
  status: "writing" | "finished" | "cut_off" | "refused" | "stopped" | "failed";
  usage?: Usage;
  /** Set when a different model than the chosen one wrote the answer. */
  answeredBy?: string;
  /** Why the answer failed. The details are the company's own words. */
  problem?: { code: string; details: string };
};

export type Chat = {
  id: string;
  title: string;
  /** What it cost so far, with the answers that were replaced. Null if no price is known. */
  cost_usd?: number | null;
  /** True if a part of the cost is an estimate, or missing because its price is unknown. */
  estimated?: boolean;
  /** Missing until the chat is opened. Only then does the server send them. */
  turns?: Turn[];
  /** Why the turns could not be loaded. */
  problem?: ApiError;
};

export type Chats = {
  /** The chat that was used last comes first. */
  all: Chat[];
  /** The chat on the screen, or null for the start screen. */
  openId: string | null;
  /** Whether the server has sent the list, or why that failed. */
  list: "loading" | "loaded" | ApiError;
};

/** A turn as the server sends it. */
type SavedTurn = {
  id: string;
  question: string;
  answer: string;
  provider: ProviderId;
  model: string;
  model_name: string;
  answered_by: string | null;
  status: Turn["status"];
  problem: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_usd: number | null;
  estimated: boolean;
};

// Remembered in this tab, so that a refresh shows the same chat again.
const OPEN_CHAT_NAME = "omnichat.open-chat";

const store = createStore<Chats>(() => ({
  all: [],
  openId: sessionStorage.getItem(OPEN_CHAT_NAME),
  list: "loading",
}));

/** The requests that are still running, by the id of their chat. */
const requests = new Map<string, AbortController>();

export const useChats = store.useValue;

/** Whether the page shows a chat. If not, it shows the start screen. */
export function isChatOpen({ all, openId, list }: Chats): boolean {
  // After a refresh, the chat that was open is only found when the list is here.
  return all.some(({ id }) => id === openId) || (openId !== null && list === "loading");
}

function changeChat(id: string, change: (chat: Chat) => Partial<Chat>) {
  const chats = store.get();
  store.set({
    ...chats,
    all: chats.all.map((chat) => (chat.id === id ? { ...chat, ...change(chat) } : chat)),
  });
}

function changeLastTurn(id: string, change: Partial<Turn>) {
  changeChat(id, ({ turns = [] }) => ({
    turns: turns.map((turn, index) => (index === turns.length - 1 ? { ...turn, ...change } : turn)),
  }));
}

/** Note what the last answer of a chat used, and add its cost to that of the chat. */
function addUsage(id: string, usage: Usage) {
  changeLastTurn(id, { usage });
  changeChat(id, ({ cost_usd, estimated }) =>
    usage.cost_usd == null
      ? { estimated: true }
      : { cost_usd: (cost_usd ?? 0) + usage.cost_usd, estimated: estimated || usage.estimated },
  );
}

/** Get the list of chats from the server. */
export async function loadChats() {
  store.set({ ...store.get(), list: "loading" });
  try {
    const response = await callApi("/api/conversations");
    const saved: Chat[] = await response.json();

    // Someone can ask a question before the list is here. Keep what this tab knows already.
    const { all, openId } = store.get();
    const onlyHere = all.filter(({ id }) => !saved.some((chat) => chat.id === id));
    const merged = saved.map((chat) => all.find(({ id }) => id === chat.id) ?? chat);
    const chats = [...onlyHere, ...merged];
    store.set({ all: chats, openId, list: "loaded" });
    openChat(chats.some(({ id }) => id === openId) ? openId : null);
  } catch (error) {
    store.set({ ...store.get(), list: toApiError(error) });
  }
}

/** Show another chat, or the start screen. An answer that is being written carries on. */
export function openChat(id: string | null) {
  store.set({ ...store.get(), openId: id });
  if (id) sessionStorage.setItem(OPEN_CHAT_NAME, id);
  else sessionStorage.removeItem(OPEN_CHAT_NAME);

  const chat = store.get().all.find((chat) => chat.id === id);
  if (chat && !chat.turns) void loadTurns(chat.id);
}

/** Get the questions and answers of a chat from the server. */
async function loadTurns(id: string) {
  changeChat(id, () => ({ problem: undefined }));
  try {
    const response = await callApi(`/api/conversations/${id}`);
    const saved: SavedTurn[] = await response.json();
    changeChat(id, ({ turns }) => ({ turns: turns ?? saved.map(toTurn) }));
  } catch (error) {
    changeChat(id, () => ({ problem: toApiError(error) }));
  }
}

function toTurn(saved: SavedTurn): Turn {
  const { id, question, answer, input_tokens: input, output_tokens: output, cost_usd, estimated } = saved;
  const problem = saved.problem ?? (saved.status === "refused" ? "refused" : null);
  return {
    id,
    question,
    answer,
    model: { provider: saved.provider, id: saved.model, name: saved.model_name },
    // This tab is not receiving that answer, so nothing more will appear here.
    status: saved.status === "writing" ? "stopped" : saved.status,
    usage: input !== null && output !== null ? { input, output, cost_usd, estimated } : undefined,
    answeredBy: saved.answered_by ?? undefined,
    problem: problem ? { code: problem, details: "" } : undefined,
  };
}

/** Delete a chat for good. */
export async function deleteChat(id: string) {
  stopAnswer(id);
  try {
    await callApi(`/api/conversations/${id}`, { method: "DELETE" });
  } catch (error) {
    // If the server doesn't have the chat, there is nothing left to delete there.
    if (toApiError(error).code !== "chat_not_found") throw error;
  }
  const chats = store.get();
  store.set({ ...chats, all: chats.all.filter((chat) => chat.id !== id) });
  if (chats.openId === id) openChat(null);
}

/** Ask a question in the open chat, or in a new one if none is open. */
export function ask(question: string, model: ChosenModel, key: string) {
  const { all, openId } = store.get();
  const chat = all.find(({ id }) => id === openId) ?? {
    id: crypto.randomUUID(),
    // The server gives the chat the same name. This way nobody has to wait for it.
    title: question.split(/\s+/).slice(0, 6).join(" "),
  };
  const turn: Turn = { id: crypto.randomUUID(), question, answer: "", model, status: "writing" };
  void answer(chat, [...(chat.turns ?? []), turn], key);
}

/** Ask the last question of a chat again, with whichever model is chosen now. */
export function askAgain(chat: Chat, model: ChosenModel, key: string) {
  const turns = chat.turns ?? [];
  const { id, question } = turns.at(-1)!;
  // The server knows this id, so it replaces the old answer.
  void answer(chat, [...turns.slice(0, -1), { id, question, answer: "", model, status: "writing" }], key);
}

export function stopAnswer(chatId: string) {
  requests.get(chatId)?.abort();
}

/** Get the answer to the last of these turns, and show it while it is being written. */
async function answer(chat: Chat, turns: Turn[], key: string) {
  const { id: question_id, question, model } = turns.at(-1)!;
  const chatId = chat.id;
  const request = new AbortController();
  requests.set(chatId, request);

  // The chat is now the one that was used last, so it moves to the top of the list.
  const others = store.get().all.filter(({ id }) => id !== chatId);
  store.set({ ...store.get(), all: [{ ...chat, turns }, ...others] });
  openChat(chatId);

  let text = "";
  let hasUsage = false;
  try {
    await streamChat(
      {
        conversation_id: chatId,
        question_id,
        question,
        provider: model.provider,
        model: model.id,
        model_name: model.name,
      },
      key,
      (event) => {
        if (event.type === "token") {
          text += event.text;
          changeLastTurn(chatId, { answer: withoutThinking(text) });
        } else if (event.type === "usage") {
          hasUsage = true;
          addUsage(chatId, event);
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
      const { code, details } = toApiError(error);
      changeLastTurn(chatId, { status: "failed", problem: { code, details } });
    }
  } finally {
    requests.delete(chatId);
    // An answer without an end has used something too. If nobody can tell what, that is all right.
    if (!hasUsage && (text || request.signal.aborted)) loadMissingUsage(chatId, question_id).catch(() => {});
  }
}

/** Ask the server what an answer used that was stopped or failed midway. */
async function loadMissingUsage(chatId: string, turnId: string) {
  // The server only writes it down when it notices that nobody listens any more.
  for (const seconds of [1, 5]) {
    await new Promise((resolve) => setTimeout(resolve, seconds * 1000));
    const response = await callApi(`/api/conversations/${chatId}`);
    const saved: SavedTurn[] = await response.json();

    // In the meantime, the question may have been asked again, or another one.
    const turn = store.get().all.find(({ id }) => id === chatId)?.turns?.at(-1);
    if (turn?.id !== turnId || turn.status === "writing" || turn.usage) return;

    const usage = saved.map(toTurn).find(({ id }) => id === turnId)?.usage;
    if (usage) return addUsage(chatId, usage);
  }
}

/** Some open models begin with their private thinking, in a <think> tag. Leave that out. */
function withoutThinking(text: string): string {
  return text.replace(/^\s*<think>[^]*?(<\/think>\s*|$)/, "");
}
