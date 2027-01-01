/** Shows amounts of money in the currency that the user has chosen. */

import { callApi } from "@/lib/api";
import { getTimeZone } from "@/lib/dates";
import { createStore } from "@/lib/store";

/** What one US dollar is worth in every currency, on a certain day. */
type Rates = { date: string; per_usd: Record<string, number> };

/** These come first in the list of currencies. All others follow by name. */
const COMMON_CURRENCIES = ["INR", "USD", "EUR", "GBP", "JPY", "AED", "CNY", "SAR", "SGD", "AUD", "CAD", "CHF"];

/** Amounts below this are too small to be worth reading. */
export const SMALLEST = 0.0001;

// Unlike a key, this is no secret, so the browser may remember it after the tab is closed.
const CURRENCY_NAME = "omnichat.currency";

const currencyStore = createStore(
  () => localStorage.getItem(CURRENCY_NAME) ?? (getTimeZone() === "Asia/Kolkata" ? "INR" : "USD"),
);

const ratesStore = createStore<Rates | "loading" | "failed">(() => "loading");

export async function loadRates() {
  try {
    const response = await callApi("/api/rates");
    ratesStore.set(await response.json());
  } catch {
    ratesStore.set("failed");
  }
}

export const useChosenCurrency = currencyStore.useValue;

export function chooseCurrency(currency: string) {
  localStorage.setItem(CURRENCY_NAME, currency);
  currencyStore.set(currency);
}

export type Money = {
  /** The chosen currency. Without an exchange rate for it, this is the US dollar. */
  currency: string;
  /** Undefined if they couldn't be loaded. */
  rates?: Rates;
  /** Turn US dollars into the chosen currency. */
  convert: (usd: number) => number;
  /** Turn US dollars into a text in the chosen currency. An estimate gets a "~" in front. */
  format: (usd: number, isEstimate?: boolean) => string;
};

/** How to show amounts. It is undefined until the exchange rates are here or have failed. */
export function useMoney(): Money | undefined {
  const chosen = currencyStore.useValue();
  const loaded = ratesStore.useValue();
  if (!chosen || !loaded || loaded === "loading") return undefined;

  const rates = loaded === "failed" ? undefined : loaded;
  const rate = rates?.per_usd[chosen];
  const currency = rate ? chosen : "USD";
  const convert = (usd: number) => usd * (rate ?? 1);
  return {
    currency,
    rates,
    convert,
    format: (usd, isEstimate = false) => {
      const text = formatMoney(convert(usd), currency);
      return isEstimate && convert(usd) >= SMALLEST ? `~${text}` : text;
    },
  };
}

/** Write an amount as is usual for its currency, but never round a small one down to nothing. */
export function formatMoney(amount: number, currency: string, options?: Intl.NumberFormatOptions): string {
  const format = (more?: Intl.NumberFormatOptions) =>
    new Intl.NumberFormat(undefined, { style: "currency", currency, ...options, ...more });

  const size = Math.abs(amount);
  if (size === 0) return format({ minimumFractionDigits: 0, maximumFractionDigits: 0 }).format(0);
  if (size < SMALLEST) return `<${format({ maximumFractionDigits: 4 }).format(SMALLEST)}`;

  // Two digits that say something: 0.42 needs two decimal places, and 0.0042 needs four.
  const places = 1 - Math.floor(Math.log10(size));
  const { maximumFractionDigits: usual = 2 } = format().resolvedOptions();
  return format({ maximumFractionDigits: Math.max(places, usual) }).format(amount);
}

/** Currencies that are so new that some browsers only know their codes. */
const NEW_CURRENCIES: Record<string, string> = {
  SLE: "Sierra Leonean leones",
  XCG: "Caribbean guilders",
  ZWG: "Zimbabwean gold",
};

/** The currencies to choose from, or only the current one while there are no exchange rates. */
export function listCurrencies(rates: Rates | undefined, current: string): { code: string; name: string }[] {
  const all = (rates ? Object.keys(rates.per_usd) : [current]).map((code) => {
    // The name as it is in a sentence, such as "Indian rupees".
    const parts = new Intl.NumberFormat("en", { style: "currency", currency: code, currencyDisplay: "name" }).formatToParts(2);
    return { code, name: NEW_CURRENCIES[code] ?? parts.find(({ type }) => type === "currency")?.value ?? code };
  });
  const common = COMMON_CURRENCIES.flatMap((code) => all.filter((currency) => currency.code === code));
  const others = all.filter(({ code }) => !COMMON_CURRENCIES.includes(code));
  return [...common, ...others.sort((a, b) => a.name.localeCompare(b.name))];
}
