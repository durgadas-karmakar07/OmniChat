"use client";

import { useEffect, useRef } from "react";

import { Icon } from "@/components/icons";
import { explainProblem } from "@/lib/api";
import { clearRefusals, removeDraft, type Draft, type Refusal } from "@/lib/attachments";

/** What was added to the next question, in one row above the message. */
export function Drafts({ drafts }: { drafts: Draft[] }) {
  const listRef = useRef<HTMLUListElement>(null);

  // The row scrolls sideways instead of growing. Show what was added last.
  useEffect(() => {
    listRef.current?.scrollTo({ left: listRef.current.scrollWidth });
  }, [drafts.length]);

  return (
    <ul ref={listRef} aria-label="Added to your message" className="drafts">
      {drafts.map((draft) => (
        <DraftItem key={draft.key} draft={draft} />
      ))}
    </ul>
  );
}

function DraftItem({ draft }: { draft: Draft }) {
  const { key, kind, name, picture, saved } = draft;
  const note = !saved ? "Reading…" : saved.is_cut ? "First part only" : undefined;

  return (
    <li className="attachment" aria-busy={!saved} title={name}>
      {picture ? (
        // eslint-disable-next-line @next/next/no-img-element -- It is made in the browser.
        <img src={picture} alt={name} />
      ) : (
        <Icon name={kind} />
      )}
      {(!picture || note) && (
        <span className="min-w-0 pr-1">
          {!picture && <span className="block truncate">{name}</span>}
          {note && <span className="block text-sm text-muted">{note}</span>}
        </span>
      )}
      <button type="button" className="button-icon" aria-label={`Remove ${name}`} title="Remove" onClick={() => removeDraft(key)}>
        <Icon name="close" />
      </button>
    </li>
  );
}

/** Says what could not be added, and what to do about it. */
export function Refusals({ refusals }: { refusals: Refusal[] }) {
  return (
    <div role="alert" className="flex items-start pl-3">
      <ul className="max-h-[min(8rem,25dvh)] flex-1 space-y-2 overflow-y-auto py-2 leading-snug">
        {refusals.map(({ key, name, code }) => (
          <li key={key} className="wrap-anywhere">
            {name && <strong className="font-semibold">{name} wasn&apos;t added. </strong>}
            {explainProblem(code, "OmniChat")}
          </li>
        ))}
      </ul>
      <button type="button" className="button-icon" aria-label="Hide this message" title="Hide" onClick={clearRefusals}>
        <Icon name="close" />
      </button>
    </div>
  );
}
