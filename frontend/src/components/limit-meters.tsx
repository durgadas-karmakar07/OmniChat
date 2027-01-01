import { formatAge, formatDuration, formatMoment } from "@/lib/dates";
import type { Money } from "@/lib/money";
import { LOW_FROM_PERCENT, readLimit, type Limit } from "@/lib/usage";

const UNITS = {
  requests: "Requests",
  tokens: "Tokens",
  input_tokens: "Tokens read",
  output_tokens: "Tokens written",
  project_tokens: "Project tokens",
  usd: "Spending limit",
  free_requests: "Free questions",
};

type LimitMetersProps = {
  limits: Limit[];
  /** When the company sent these numbers. */
  seenAt: number;
  now: number;
  money: Money;
};

/** Limits as bars that fill up, with the time when each of them starts again. */
export function LimitMeters({ limits, seenAt, now, money }: LimitMetersProps) {
  if (limits.length === 0) return null;
  return (
    <ul className="meters">
      {limits.map((limit) => {
        const { unit, per } = limit;
        const { used, percent, resetsAt } = readLimit(limit, seenAt, now);
        const format = (amount: number) => (unit === "usd" ? money.format(amount) : amount.toLocaleString());
        return (
          <li key={`${unit}-${per}`} className="meter" data-is-low={percent >= LOW_FROM_PERCENT || undefined}>
            <p>
              {UNITS[unit]}
              {per && ` per ${per}`}
            </p>
            <div className="meter-bar" aria-hidden="true">
              <div style={{ width: `${percent}%` }} />
            </div>
            {limit.limit > 0 ? (
              <p className="text-sm text-muted">
                <strong>{formatPercent(percent)} used</strong>, {format(used)} of {format(limit.limit)}.
                {resetsAt &&
                  (resetsAt > now
                    ? ` Resets ${formatMoment(resetsAt, now)} (in ${formatDuration(resetsAt - now)}).`
                    : ` Reset ${formatAge(now - resetsAt)}.`)}
              </p>
            ) : (
              <p className="text-sm text-muted">
                <strong>None allowed</strong> with your key.
              </p>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** Round down, so that 100% means that nothing is left. A small part doesn't become 0%. */
function formatPercent(percent: number): string {
  return percent > 0 && percent < 1 ? "<1%" : `${Math.floor(percent)}%`;
}
