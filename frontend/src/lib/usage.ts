/** What the user's answers have cost, and the limits of their keys. The server notes both. */

import { callApi, toApiError, type ApiError } from "@/lib/api";
import { getLastDays, getMonth, getTimeZone, type Day } from "@/lib/dates";
import type { Keys } from "@/lib/keys";
import { PROVIDERS, type Provider, type ProviderId } from "@/lib/providers";
import { createStore } from "@/lib/store";

/** What some answers used together: those of a day, a model, a chat or the whole time. */
export type Totals = {
  answers: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  /** How many of the answers have tokens that the server had to count itself. */
  estimated_answers: number;
  /** How many of the answers come from a model without a known price. */
  unpriced_answers: number;
};

type ModelName = { provider: ProviderId; model: string; name: string };

type Summary = {
  total: Totals;
  days: (Totals & { date: Day; provider: ProviderId })[];
  models: (Totals & ModelName)[];
  chats: (Totals & { id: string; title: string })[];
  /** The day that the prices of the models are from. */
  prices_date: Day;
};

export type Limit = {
  unit: "requests" | "tokens" | "input_tokens" | "output_tokens" | "project_tokens" | "usd" | "free_requests";
  /** Null if the company doesn't say it, or if the limit is for good. */
  per: "second" | "minute" | "hour" | "day" | "week" | "month" | null;
  limit: number;
  remaining: number;
  /** When nothing of the limit is used any more, if that is known. */
  resets_at: string | null;
};

/**
 * The limits of one model, as its company sent them together with an answer. Gemini only names a
 * limit when it is reached. From then on, the server counts, and `seen_at` is the time of its reply.
 */
type ModelLimits = ModelName & { seen_at: string; limits: Limit[] };

/** What a company tells about the account behind a key. */
export type Account = {
  balances: { currency: string; amount: number }[];
  spent: { day: number; week: number; month: number; total: number } | null;
  limits: Limit[];
};

export type Period = "today" | "7-days" | "30-days" | "this-month" | "last-month" | "own-days";

/** Everything the server knows about the days from the first to the last one. */
export type Report = Summary & {
  first: Day;
  last: Day;
  limits: ModelLimits[];
  loadedAt: number;
};

type Usage = {
  period: Period;
  /** The first and the last day to show if the period is "own-days". */
  ownDays: [Day, Day];
  /** The last report that arrived. It is still about the period before while `isLoading`. */
  report?: Report;
  isLoading: boolean;
  problem?: ApiError;
};

const store = createStore<Usage>(() => ({ period: "30-days", ownDays: getLastDays(30), isLoading: true }));

export const useUsage = store.useValue;

function getDays({ period, ownDays }: Usage): [Day, Day] {
  switch (period) {
    case "today":
      return getLastDays(1);
    case "7-days":
      return getLastDays(7);
    case "30-days":
      return getLastDays(30);
    case "this-month":
      return getMonth(0);
    case "last-month":
      return getMonth(-1);
    case "own-days":
      return ownDays[0] < ownDays[1] ? ownDays : [ownDays[1], ownDays[0]];
  }
}

/** False if the report is still about the days that were chosen before. */
export function isAboutChosenDays(usage: Usage): boolean {
  const [first, last] = getDays(usage);
  return usage.report?.first === first && usage.report.last === last;
}

export function sumTotals(parts: Totals[]): Totals {
  const sum = { answers: 0, input_tokens: 0, output_tokens: 0, cost_usd: 0, estimated_answers: 0, unpriced_answers: 0 };
  for (const part of parts) {
    for (const name of Object.keys(sum) as (keyof Totals)[]) sum[name] += part[name];
  }
  return sum;
}

function countAnswers(count: number): string {
  return count === 1 ? "1 answer" : `${count.toLocaleString()} answers`;
}

/** Say what some answers used, such as "3 answers, 1,204 tokens read, 310 written". */
export function describeTotals({ answers, input_tokens, output_tokens }: Totals): string {
  if (answers === 0) return "no answers in this time";
  return `${countAnswers(answers)}, ${input_tokens.toLocaleString()} tokens read, ${output_tokens.toLocaleString()} written`;
}

/** Choose the time to look at. */
export function choosePeriod(change: Partial<Pick<Usage, "period" | "ownDays">>) {
  store.set({ ...store.get(), ...change });
  void loadUsage();
}

/** Changes with every request, so that a slow reply can't replace the one that is wanted now. */
let newest = 0;

export async function loadUsage() {
  const request = ++newest;
  store.set({ ...store.get(), isLoading: true, problem: undefined });

  const [first, last] = getDays(store.get());
  const query = new URLSearchParams({ from: first, to: last, timezone: getTimeZone() });
  try {
    const [summary, limits] = await Promise.all([
      getJson<Summary>(`/api/usage/summary?${query}`),
      getJson<ModelLimits[]>("/api/usage/limits"),
    ]);
    if (request !== newest) return;
    store.set({ ...store.get(), report: { ...summary, first, last, limits, loadedAt: Date.now() }, isLoading: false });
  } catch (error) {
    if (request !== newest) return;
    store.set({ ...store.get(), isLoading: false, problem: toApiError(error) });
  }
}

async function getJson<T>(path: string, key?: string): Promise<T> {
  const response = await callApi(path, { key });
  return response.json();
}

const HOUR = 60 * 60_000;
/** How long the numbers of a limit can stay used, in milliseconds. */
const LENGTHS = { second: 1000, minute: 60_000, hour: HOUR, day: 24 * HOUR, week: 7 * 24 * HOUR, month: 31 * 24 * HOUR };

/**
 * Work out how much of a limit is used now. Its numbers are from `seenAt`, and a limit that has
 * been reset since then is completely free again.
 */
export function readLimit({ per, limit, remaining, resets_at }: Limit, seenAt: number, now: number) {
  const resetsAt = resets_at === null ? undefined : Date.parse(resets_at);
  // If the company doesn't say when, it has happened at the latest when the period is over.
  const isReset = now >= (resetsAt ?? (per ? seenAt + LENGTHS[per] : Infinity));
  const used = isReset ? 0 : Math.min(Math.max(limit - remaining, 0), limit);
  // A limit of 0 means that the key can't use this model at all.
  return { used, percent: limit > 0 ? (100 * used) / limit : 100, resetsAt };
}

/** From here on, a limit is nearly used up and needs attention. */
export const LOW_FROM_PERCENT = 90;

export type Company = Totals & {
  provider: Provider;
  models: (Totals & ModelName & { seen?: ModelLimits; isLow: boolean })[];
  /** True if one of its limits is nearly used up. */
  isLow: boolean;
};

/** Put together what is known about each company and its models. The most important ones come first. */
export function groupByCompany({ models, limits, loadedAt }: Report): Company[] {
  const isSame = (a: ModelName, b: ModelName) => a.provider === b.provider && a.model === b.model;

  // Some limits are about a model that gave no answer in the chosen time.
  const unusedModels = limits
    .filter((seen) => !models.some((model) => isSame(model, seen)))
    .map(({ provider, model, name }) => ({ provider, model, name, ...sumTotals([]) }));

  const all = [...models, ...unusedModels].map((model) => {
    const seen = limits.find((other) => isSame(other, model));
    // As it was when the report arrived. The order must not change while someone is reading.
    const isLow = seen?.limits.some((limit) => readLimit(limit, Date.parse(seen.seen_at), loadedAt).percent >= LOW_FROM_PERCENT);
    return { ...model, seen, isLow: isLow ?? false };
  });
  return PROVIDERS.map((provider) => {
    const models = all.filter((model) => model.provider === provider.id).sort(byImportance);
    return { provider, models, ...sumTotals(models), isLow: models.some(({ isLow }) => isLow) };
  }).sort(byImportance);
}

type Important = Totals & { isLow: boolean };

/** Limits that are nearly used up come first, and then what cost the most. */
function byImportance(a: Important, b: Important): number {
  return Number(b.isLow) - Number(a.isLow) || b.cost_usd - a.cost_usd || b.answers - a.answers;
}

/** The companies that tell more about an account, but only when they are asked with its key. */
const ACCOUNT_PROVIDERS = ["deepseek", "openrouter"] as const;

/** What these companies told, or the reason why they didn't. */
const accountStore = createStore<Partial<Record<ProviderId, Account | ApiError>>>(() => ({}));

export const useAccounts = accountStore.useValue;

export async function loadAccounts(keys: Keys) {
  await Promise.all(
    ACCOUNT_PROVIDERS.map(async (provider) => {
      const key = keys[provider];
      if (!key) return;
      const account = await getJson<Account>(`/api/usage/account?provider=${provider}`, key).catch(toApiError);
      accountStore.set({ ...accountStore.get(), [provider]: account });
    }),
  );
}
