"use client";

import { useEffect } from "react";

import { Companies } from "@/components/companies";
import { Icon } from "@/components/icons";
import { ServerNotice } from "@/components/server-notice";
import { ShortList } from "@/components/short-list";
import { Spending } from "@/components/spending";
import { UsageRow } from "@/components/usage-row";
import { explainProblem } from "@/lib/api";
import { useChats } from "@/lib/chats";
import { formatDay } from "@/lib/dates";
import { useKeys } from "@/lib/keys";
import { useMoney, type Money } from "@/lib/money";
import type { ProviderId } from "@/lib/providers";
import { goToChat } from "@/lib/screen";
import { describeTotals, isAboutChosenDays, loadAccounts, loadUsage, useUsage, type Report } from "@/lib/usage";

/** The usage screen: what was spent, where, and how much of the limits is left. */
export function Usage({ onEditKey }: { onEditKey: (provider: ProviderId) => void }) {
  const usage = useUsage();
  const money = useMoney();
  const keys = useKeys();
  const answersInProgress = useChats()?.all.filter(({ turns }) => turns?.at(-1)?.status === "writing").length;

  // Also look again when an answer ends that was still being written when this screen was opened.
  useEffect(() => {
    void loadUsage();
    void loadAccounts(keys ?? {});
  }, [keys, answersInProgress]);

  if (!usage || !keys) return null;
  const { period, ownDays, isLoading, problem } = usage;
  // Older numbers stay when new ones can't be loaded, but not below the name of another time.
  const report = problem && !isAboutChosenDays(usage) ? undefined : usage.report;
  return (
    <main className="usage">
      <div className="column">
        <ServerNotice />
        {problem && (
          <div role="alert" className="notice">
            <p>
              Your usage couldn&apos;t be loaded.{" "}
              {/* In a chat, this code means that the chat is too long. Here, the server knows the reason. */}
              {problem.code === "bad_request" ? problem.details : explainProblem(problem.code, "OmniChat")}
              {report && " Below are the last numbers that arrived."}
            </p>
            <button type="button" className="button-text -ml-3" onClick={() => void loadUsage()}>
              <Icon name="retry" />
              Try again
            </button>
          </div>
        )}
      </div>
      {(usage.report || !problem) && (
        <div className="usage-columns" data-is-old={(report && isLoading) || undefined}>
          <Spending period={period} ownDays={ownDays} report={report} money={money} />
          {report && money ? (
            <div className="numbers">
              <Companies report={report} keys={keys} money={money} onEditKey={onEditKey} />
              <TopChats report={report} money={money} />
              <HowItIsCounted report={report} money={money} />
            </div>
          ) : (
            !problem && <p className="text-muted motion-safe:animate-pulse">Loading your usage…</p>
          )}
        </div>
      )}
    </main>
  );
}

/** The chats that cost the most. */
function TopChats({ report, money }: { report: Report; money: Money }) {
  const chats = useChats();
  // A chat that was deleted while this screen is open can't be opened any more.
  const shown = report.chats.filter(({ id }) => chats?.list !== "loaded" || chats.all.some((chat) => chat.id === id));
  if (shown.length === 0) return null;
  return (
    <section aria-labelledby="top-chats" className="usage-part">
      <h2 id="top-chats">{report.total.cost_usd > 0 ? "Chats that cost the most" : "Chats that used the most tokens"}</h2>
      <ShortList what="chats">
        {shown.map((chat) => (
          <li key={chat.id}>
            <button type="button" className="usage-chat" onClick={() => goToChat(chat.id)}>
              <UsageRow name={chat.title} details={describeTotals(chat)} totals={chat} money={money} />
            </button>
          </li>
        ))}
      </ShortList>
    </section>
  );
}

function HowItIsCounted({ report, money }: { report: Report; money: Money }) {
  const format = (day: string) => formatDay(day, { day: "numeric", month: "long", year: "numeric" });
  return (
    <section aria-labelledby="how-it-is-counted" className="usage-part">
      <h2 id="how-it-is-counted">How this is counted</h2>
      <p className="mt-2 max-w-prose text-muted">
        Only what you ask through OmniChat is counted, including chats that you have deleted. The prices of the models
        are from {format(report.prices_date)}
        {money.rates && `, and the exchange rates are from ${format(money.rates.date)}`}. If a model has no known
        price, only its tokens are counted. A “~” marks an estimate: the company sent no numbers, for example because
        you stopped the answer, so OmniChat counted the tokens itself.
      </p>
    </section>
  );
}
