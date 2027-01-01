"use client";

import { useMemo, type CSSProperties, type ReactNode } from "react";

import { Icon } from "@/components/icons";
import { UsageChart } from "@/components/usage-chart";
import { toDay, type Day } from "@/lib/dates";
import { chooseCurrency, formatMoney, listCurrencies, loadRates, useChosenCurrency, type Money } from "@/lib/money";
import { choosePeriod, describeTotals, type Period, type Report } from "@/lib/usage";

/** The times to choose from, as they fit into the sentence below the amount. */
const PERIODS: Record<Period, string> = {
  today: "today",
  "7-days": "in the last 7 days",
  "30-days": "in the last 30 days",
  "this-month": "this month",
  "last-month": "last month",
  "own-days": "between two days",
};

type SpendingProps = {
  period: Period;
  ownDays: [Day, Day];
  /** Undefined until it is loaded. */
  report: Report | undefined;
  money: Money | undefined;
};

/** How much was spent. The sentence below the amount says when and in which currency, and changes both. */
export function Spending({ period, ownDays, report, money }: SpendingProps) {
  const chosenCurrency = useChosenCurrency() ?? "USD";
  const currency = money?.currency ?? chosenCurrency;
  const currencies = useMemo(() => listCurrencies(money?.rates, currency), [money?.rates, currency]);
  const total = report?.total;
  const amount = total && money ? money.format(total.cost_usd, total.estimated_answers > 0) : "…";

  return (
    <section aria-label="Spending" className="spending">
      <p className="amount numbers" aria-live="polite" style={{ "--length": amount.length } as CSSProperties}>
        {amount.startsWith("~") && <span className="text-muted">~</span>}
        {amount.replace("~", "")}
      </p>
      <p className="mt-1 text-xl">
        spent{" "}
        <Word label="Time" value={period} onChange={(value) => choosePeriod({ period: value as Period })}>
          {Object.entries(PERIODS).map(([value, text]) => (
            <option key={value} value={value}>
              {text}
            </option>
          ))}
        </Word>{" "}
        <span className="inline-block max-w-full">
          in{" "}
          <Word label="Currency" value={currency} onChange={chooseCurrency}>
            {currencies.map(({ code, name }) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </Word>
        </span>
      </p>
      {period === "own-days" && <OwnDays days={ownDays} />}

      {report && money && (
        <div className="numbers">
          {!money.rates && (
            <p className="mt-3 text-muted">
              The exchange rates couldn&apos;t be loaded, so this is in US dollars.{" "}
              <button type="button" className="underline underline-offset-4" onClick={() => void loadRates()}>
                Try again
              </button>
            </p>
          )}
          <Explanation report={report} currency={currency} />
          {report.total.answers > 0 && report.first !== report.last && <UsageChart report={report} money={money} />}
        </div>
      )}
    </section>
  );
}

type WordProps = {
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
};

/** A choice in the middle of a sentence. */
function Word({ label, value, onChange, children }: WordProps) {
  return (
    <span className="word">
      <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
        {children}
      </select>
      <Icon name="down" />
    </span>
  );
}

function OwnDays({ days }: { days: [Day, Day] }) {
  function change(index: 0 | 1, { validity, value }: HTMLInputElement) {
    // While someone types a year, there are moments when it is the year 2 or 20.
    if (validity.valid) choosePeriod({ ownDays: index === 0 ? [value, days[1]] : [days[0], value] });
  }

  return (
    <div className="mt-4 flex flex-wrap gap-3">
      {([0, 1] as const).map((index) => (
        <label key={index} className="text-muted">
          {index === 0 ? "First day" : "Last day"}
          <input
            type="date"
            required
            min="2026-01-01"
            max={toDay(new Date())}
            defaultValue={days[index]}
            onChange={(event) => change(index, event.target)}
            className="field mt-1 block text-ink"
          />
        </label>
      ))}
    </div>
  );
}

/** The amount in US dollars, which the companies charge, and what it was spent on. */
function Explanation({ report: { total }, currency }: { report: Report; currency: string }) {
  if (total.answers === 0) return <p className="mt-3 text-muted">You got no answers in this time.</p>;
  return (
    <p className="mt-3 text-muted">
      {currency !== "USD" && total.cost_usd > 0 && `That is ${formatMoney(total.cost_usd, "USD")} for `}
      {describeTotals(total)}.
      {total.unpriced_answers > 0 &&
        ` The amount is without ${total.unpriced_answers.toLocaleString()} of them, because the price of the model is unknown.`}
    </p>
  );
}
