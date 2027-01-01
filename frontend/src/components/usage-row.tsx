import type { Money } from "@/lib/money";
import type { Totals } from "@/lib/usage";

type UsageRowProps = {
  /** The name of a model, or the title of a chat. */
  name: string;
  details: string;
  totals: Totals;
  money: Money;
};

/** One line of a list: a model or a chat, what it has used, and what that cost. */
export function UsageRow({ name, details, totals, money }: UsageRowProps) {
  const isUnknown = totals.answers > 0 && totals.unpriced_answers === totals.answers;
  return (
    <span className="usage-row">
      <span className="wrap-anywhere">{name}</span>
      <span className="details">{details}</span>
      <span className="usage-amount">
        {isUnknown ? "Price unknown" : money.format(totals.cost_usd, totals.estimated_answers > 0)}
      </span>
    </span>
  );
}
