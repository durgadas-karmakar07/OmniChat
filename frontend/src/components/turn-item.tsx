"use client";

import { useDeferredValue, type Ref } from "react";

import { CopyButton } from "@/components/copy-button";
import { Icon } from "@/components/icons";
import { Markdown } from "@/components/markdown";
import { ModelName } from "@/components/model-name";
import { Question } from "@/components/question";
import { explainProblem } from "@/lib/api";
import type { Turn } from "@/lib/chats";
import { useMoney } from "@/lib/money";
import { getProvider, type ProviderId } from "@/lib/providers";

type TurnItemProps = {
  turn: Turn;
  /** Only the last answer of a chat can be asked for again. */
  isLast: boolean;
  /** True while an answer is being written in this chat. */
  isWriting: boolean;
  onEdit: (question: string) => Promise<boolean>;
  onAskAgain: () => void;
  onEditKey: (provider: ProviderId) => void;
  onPickModel: () => void;
  ref?: Ref<HTMLLIElement>;
};

/** The user's question on the right, and below it the answer over the full width. */
export function TurnItem(props: TurnItemProps) {
  const { turn, isLast, isWriting, onEdit, onAskAgain, onEditKey, onPickModel, ref } = props;
  const { model, status, usage, answeredBy, problem } = turn;
  const provider = getProvider(model.provider);
  const money = useMoney();
  // When text arrives faster than the page can draw it, this skips some of the steps.
  const answer = useDeferredValue(turn.answer);

  return (
    <li ref={ref} className="turn">
      <Question turn={turn} isLast={isLast} canEdit={!isWriting} onEdit={onEdit} onPickModel={onPickModel} />

      <article className="answer" aria-busy={status === "writing"}>
        <h2>
          <ModelName model={model} />
        </h2>

        <div className="mt-2 space-y-4">
          {answer && <Markdown text={answer} />}
          {status === "writing" && !answer && <p className="text-muted motion-safe:animate-pulse">Thinking…</p>}
          {status === "stopped" && <p className="text-muted">This answer was stopped.</p>}
          {status === "cut_off" && (
            <p className="text-muted">The answer reached its length limit. Ask {model.name} to continue for the rest.</p>
          )}
          {answeredBy && (
            <p className="text-muted">
              {model.name} declined this question, so {answeredBy} answered it.
            </p>
          )}
          {problem && (
            <div role="alert">
              <p className={status === "failed" ? "text-danger" : undefined}>
                {status === "refused"
                  ? `${model.name} declined to answer this.`
                  : explainProblem(problem.code, provider.name)}
              </p>
              {problem.details && (
                <p className="mt-1 text-sm text-muted">
                  {provider.name} says: {problem.details}
                </p>
              )}
            </div>
          )}
        </div>

        {status !== "writing" && (
          <footer className="mt-3 -ml-3 flex flex-wrap items-center">
            {turn.answer && <CopyButton getText={() => turn.answer} />}
            {isLast && (
              <button type="button" className="button-text" onClick={onAskAgain}>
                <Icon name="retry" />
                Try again
              </button>
            )}
            {isLast && problem?.code === "invalid_key" && (
              <button type="button" className="button-text" onClick={() => onEditKey(model.provider)}>
                Change key
              </button>
            )}
            {isLast && problem && problem.code !== "invalid_key" && (
              <button type="button" className="button-text" onClick={onPickModel}>
                Choose another model
              </button>
            )}
            {problem?.code === "rate_limited" && (
              <a href="#usage" className="button-text">
                See your limits
              </a>
            )}
            {usage && (
              <p className="ml-auto pl-3 text-sm text-muted">
                {usage.input.toLocaleString()} tokens read, {usage.output.toLocaleString()} written
                {usage.cost_usd != null && money && `, ${money.format(usage.cost_usd, usage.estimated)}`}
              </p>
            )}
          </footer>
        )}
      </article>
    </li>
  );
}
