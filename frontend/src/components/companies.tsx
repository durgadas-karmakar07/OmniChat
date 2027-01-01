"use client";

import { useEffect, useState, type ReactNode } from "react";

import { Icon } from "@/components/icons";
import { LimitMeters } from "@/components/limit-meters";
import { ShortList } from "@/components/short-list";
import { UsageRow } from "@/components/usage-row";
import { ApiError, explainProblem } from "@/lib/api";
import { formatAge } from "@/lib/dates";
import type { Keys } from "@/lib/keys";
import { formatMoney, type Money } from "@/lib/money";
import type { ProviderId } from "@/lib/providers";
import { describeTotals, groupByCompany, useAccounts, type Account, type Company, type Report } from "@/lib/usage";

type CompaniesProps = {
  report: Report;
  keys: Keys;
  money: Money;
  onEditKey: (provider: ProviderId) => void;
};

/** What was spent at each company and with each of its models, and how much of the limits is used. */
export function Companies({ report, keys, money, onEditKey }: CompaniesProps) {
  const now = useNow();
  const companies = groupByCompany(report);
  const isKnown = ({ provider, models }: Company) => models.length > 0 || Boolean(keys[provider.id]);
  const known = companies.filter(isKnown);
  const unused = companies.filter((company) => !isKnown(company));

  return (
    <>
      {known.map((company) => (
        <CompanyItem
          key={company.provider.id}
          company={company}
          share={company.cost_usd / report.total.cost_usd}
          hasKey={Boolean(keys[company.provider.id])}
          now={now}
          money={money}
          onEditKey={onEditKey}
        />
      ))}

      {unused.length > 0 && (
        <section aria-labelledby="unused-companies" className="usage-part">
          <h2 id="unused-companies">{known.length > 0 ? "Add another key" : "Add a key to begin"}</h2>
          {known.length === 0 && (
            <p className="mt-1 text-muted">
              When a model has answered you, its company appears here, with the cost and how much of the limits is used.
            </p>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            {unused.map(({ provider: { id, name } }) => (
              <button key={id} type="button" className="button-quiet" onClick={() => onEditKey(id)}>
                <Icon name="plus" />
                {name}
              </button>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

/** The current time, renewed often enough for texts such as "in 43 min". */
function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 5000);
    return () => clearInterval(timer);
  }, []);
  return now;
}

type CompanyItemProps = {
  company: Company;
  /** Its part of everything that was spent, from 0 to 1. */
  share: number;
  hasKey: boolean;
  now: number;
  money: Money;
  onEditKey: (provider: ProviderId) => void;
};

function CompanyItem({ company, share, hasKey, now, money, onEditKey }: CompanyItemProps) {
  const { provider, models, cost_usd, estimated_answers } = company;
  const account = useAccounts()?.[provider.id];
  const headingId = `company-${provider.id}`;

  return (
    <section aria-labelledby={headingId} className="usage-part">
      <div className="flex flex-wrap items-baseline justify-end gap-x-4">
        <h2 id={headingId} className="flex-1">
          {provider.name}
        </h2>
        {cost_usd > 0 && (
          // In a narrow column, it stands below the amount.
          <p className="text-sm text-muted @max-xl:order-1 @max-xl:w-full @max-xl:text-right">
            {share < 0.01 ? "<1" : Math.round(100 * share)}% of all costs
          </p>
        )}
        <p className="usage-amount text-2xl font-semibold">{money.format(cost_usd, estimated_answers > 0)}</p>
      </div>

      {hasKey && account instanceof ApiError && (
        <p className="mt-1 text-danger">{explainProblem(account.code, provider.name)}</p>
      )}
      {hasKey && account && !(account instanceof ApiError) && <AccountInfo account={account} now={now} money={money} />}

      <ShortList what="models">
        {models.map(({ seen, ...model }) => (
          <li key={model.model} className={seen ? "pt-1 pb-4" : "py-1"}>
            <UsageRow name={model.name} details={describeTotals(model)} totals={model} money={money} />
            {seen && (
              <>
                <p className="text-sm text-muted">
                  Its limits,{" "}
                  {provider.id === "gemini" ? "counted by OmniChat" : `seen ${formatAge(now - Date.parse(seen.seen_at))}`}
                </p>
                <LimitMeters limits={seen.limits} seenAt={Date.parse(seen.seen_at)} now={now} money={money} />
              </>
            )}
          </li>
        ))}
      </ShortList>

      <Notes company={company} hasKey={hasKey} onEditKey={onEditKey} />
    </section>
  );
}

/** What the company says about the account that a key belongs to. */
function AccountInfo({ account: { balances, spent, limits }, now, money }: { account: Account; now: number; money: Money }) {
  return (
    <div className="mt-1">
      {balances.map(({ currency, amount }) => {
        const rate = currency === "USD" ? 1 : money.rates?.per_usd[currency];
        const isSame = currency === money.currency || !rate;
        return (
          <p key={currency}>
            <strong className="font-semibold">{isSame ? formatMoney(amount, currency) : money.format(amount / rate)}</strong>{" "}
            left in your account{!isSame && `, which is ${formatMoney(amount, currency)}`}
          </p>
        );
      })}
      <LimitMeters limits={limits} seenAt={now} now={now} money={money} />
      {spent && spent.total > 0 && (
        <p className="mt-2 text-sm text-muted">
          Spent with this key, also outside OmniChat: {money.format(spent.day)} today, {money.format(spent.week)} this
          week, {money.format(spent.month)} this month, {money.format(spent.total)} in total.
        </p>
      )}
    </div>
  );
}

type NotesProps = {
  company: Company;
  hasKey: boolean;
  onEditKey: (provider: ProviderId) => void;
};

/** What the numbers of a company don't tell, and where to look it up. */
function Notes({ company: { provider, models, cost_usd }, hasKey, onEditKey }: NotesProps) {
  const { id, name, limitsUrl } = provider;
  const hasLimits = models.some(({ seen }) => seen);
  // These two only tell something about the account when they are asked with the key.
  const needsKey = id === "deepseek" || id === "openrouter";

  return (
    <p className="mt-2 text-sm text-muted">
      {(id === "gemini" || id === "groq") && cost_usd > 0 && "On the free tier, this costs you nothing. The amount is what a paid key would cost. "}
      {id === "gemini" &&
        (hasLimits
          ? "Google only tells about a limit when you reach it, so OmniChat counts for you. It can't count what you ask in other apps. "
          : "Google only tells about a limit when you reach it. From then on, it appears here, and OmniChat counts for you. ")}
      {id === "deepseek" && "DeepSeek doesn't limit questions or tokens, only the money in your account counts. "}
      {id !== "gemini" && !needsKey && !hasLimits && `If ${name} sends its limits with an answer, they appear here. `}
      {needsKey && !hasKey && (
        <>
          <button type="button" className="underline underline-offset-4" onClick={() => onEditKey(id)}>
            Add the key again
          </button>{" "}
          to see what is left.{" "}
        </>
      )}
      The exact numbers are <OutsideLink href={limitsUrl}>on {name}&apos;s website</OutsideLink>.
      {id === "anthropic" && (
        <>
          {" "}
          Claude Code and the Claude apps have other limits, which are{" "}
          <OutsideLink href="https://claude.ai/settings/usage">on claude.ai</OutsideLink>.
        </>
      )}
    </p>
  );
}

function OutsideLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
      {children}
    </a>
  );
}
