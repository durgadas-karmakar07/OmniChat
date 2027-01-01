"use client";

import { useState, type CSSProperties } from "react";

import { formatDay, listDays, type Day } from "@/lib/dates";
import { formatMoney, SMALLEST, type Money } from "@/lib/money";
import { describeTotals, sumTotals, type Report, type Totals } from "@/lib/usage";

/** What was used on one day, or in one month if there are many days. */
type Column = Totals & { name: string };
type Unit = "day" | "month";

const VIEWS = { cost: "Cost", tokens: "Tokens", table: "Table" };
type View = keyof typeof VIEWS;

/** Puts the days next to each other as columns, or below each other as a table. */
export function UsageChart({ report, money }: { report: Report; money: Money }) {
  const [chosen, setChosen] = useState<View>();
  // For someone who only uses free models, a chart of the cost would be empty.
  const views: View[] = report.total.cost_usd > 0 ? ["cost", "tokens", "table"] : ["tokens", "table"];
  const view = chosen && views.includes(chosen) ? chosen : views[0];

  const days = listDays(report.first, report.last);
  const unit = days.length > 92 ? "month" : "day";
  const columns = toColumns(report, days, unit);

  return (
    <div className="mt-6">
      {view === "table" ? (
        <Table columns={columns} unit={unit} money={money} />
      ) : (
        <Plot columns={columns} unit={unit} view={view} money={money} />
      )}

      <fieldset className="switch mt-3">
        <legend className="sr-only">What to show for each {unit}</legend>
        {views.map((name) => (
          <label key={name}>
            <input type="radio" name="view" className="sr-only" checked={view === name} onChange={() => setChosen(name)} />
            {VIEWS[name]}
          </label>
        ))}
      </fieldset>
    </div>
  );
}

/** Add up what belongs to the same day or month. */
function toColumns(report: Report, days: Day[], unit: Unit): Column[] {
  const getName = (day: Day) => formatDay(day, unit === "month" ? { month: "short", year: "numeric" } : undefined);

  // The server leaves out the days without an answer, but in the chart they need their place.
  const parts = new Map(days.map((day): [string, Totals[]] => [getName(day), []]));
  for (const day of report.days) parts.get(getName(day.date))?.push(day);
  return Array.from(parts, ([name, totals]) => ({ name, ...sumTotals(totals) }));
}

const countTokens = ({ input_tokens, output_tokens }: Totals) => input_tokens + output_tokens;

type PlotProps = {
  columns: Column[];
  unit: Unit;
  view: "cost" | "tokens";
  money: Money;
};

function Plot({ columns, unit, view, money }: PlotProps) {
  /** The column under the mouse or finger, or the one that the arrow keys have reached. */
  const [active, setActive] = useState<number | null>(null);

  const values = columns.map((column) => (view === "cost" ? money.convert(column.cost_usd) : countTokens(column)));
  const most = Math.max(...values);
  // As long as nobody points at a column, the highest one shows its number.
  const shown = active !== null && active < columns.length ? active : values.indexOf(most);
  const column = columns[shown];
  const amount =
    view === "cost"
      ? money.format(column.cost_usd, column.estimated_answers > 0)
      : `${countTokens(column).toLocaleString()} tokens`;

  return (
    <div className="chart">
      <p className="chart-label" style={{ "--at": shown / (columns.length - 1) } as CSSProperties} aria-hidden="true">
        <strong className="font-semibold">{amount}</strong> {column.name}
      </p>

      {getLines(most).map((line) => (
        <p key={line} className="chart-line" style={{ "--height": line / most } as CSSProperties} aria-hidden="true">
          <span>
            {view === "cost"
              ? formatMoney(line, money.currency, { trailingZeroDisplay: "stripIfInteger" })
              : line.toLocaleString(undefined, { notation: "compact" })}
          </span>
        </p>
      ))}

      <div className="chart-columns" data-is-read={active !== null || undefined} aria-hidden="true">
        {values.map((value, index) => (
          <div key={columns[index].name} data-active={index === active || undefined}>
            <div style={{ height: `${(100 * value) / (most || 1)}%` }} />
          </div>
        ))}
      </div>

      {/* An invisible slider in front of the columns. It brings the arrow keys, dragging with a finger
          and the words for screen readers, all of which the browser already knows how to do. */}
      <input
        type="range"
        aria-label={`Look at one ${unit}`}
        aria-valuetext={`${column.name}: ${amount}, ${describeTotals(column)}`}
        min={0}
        max={columns.length - 1}
        value={shown}
        style={{ "--columns": columns.length } as CSSProperties}
        onChange={(event) => setActive(Number(event.target.value))}
        onPointerMove={({ currentTarget, clientX }) => {
          const { left, width } = currentTarget.getBoundingClientRect();
          setActive(Math.min(Math.max(Math.floor(((clientX - left) / width) * columns.length), 0), columns.length - 1));
        }}
        onPointerLeave={({ pointerType }) => pointerType === "mouse" && setActive(null)}
        onBlur={() => setActive(null)}
      />

      <p className="chart-ends" aria-hidden="true">
        <span>{columns[0].name}</span>
        <span>{columns.at(-1)?.name}</span>
      </p>
    </div>
  );
}

/** One to three round numbers below the highest one, for the lines behind the columns. */
function getLines(most: number): number[] {
  if (most === 0) return [];
  const size = 10 ** Math.floor(Math.log10(most));
  const step = [0.5, 1, 2, 5].map((n) => n * size).find((step) => most / step < 4)!;
  const lines = Array.from({ length: Math.floor(most / step) }, (_, index) => (index + 1) * step);
  // Smaller amounts of money all have the same name.
  return lines.filter((line) => line >= SMALLEST);
}

function Table({ columns, unit, money }: { columns: Column[]; unit: Unit; money: Money }) {
  const name = unit === "day" ? "Day" : "Month";
  return (
    // As high as the chart, so that nothing below it moves. With tabIndex, the arrow keys can scroll it.
    <div role="region" aria-label={`Usage by ${unit}`} tabIndex={0} className="h-[12.4rem] overflow-y-auto">
      <table className="usage-table">
        <thead>
          <tr>
            <th>{name}</th>
            <th>Answers</th>
            <th>Tokens</th>
            <th>Cost</th>
          </tr>
        </thead>
        <tbody>
          {columns
            .filter(({ answers }) => answers > 0)
            .reverse()
            .map((column) => (
              <tr key={column.name}>
                <th scope="row">{column.name}</th>
                <td>{column.answers.toLocaleString()}</td>
                <td>{countTokens(column).toLocaleString()}</td>
                <td>{money.format(column.cost_usd, column.estimated_answers > 0)}</td>
              </tr>
            ))}
        </tbody>
      </table>
    </div>
  );
}
