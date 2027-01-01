"use client";

import { useRef, useState, type KeyboardEvent } from "react";

import { Attachments } from "@/components/attachments";
import { BlindModelNotice } from "@/components/blind-model-notice";
import { CopyButton } from "@/components/copy-button";
import { Icon } from "@/components/icons";
import { explainProblem, toApiError } from "@/lib/api";
import { forgetEdit, type Turn } from "@/lib/chats";
import { useCanSeePhotos, useChosenModel } from "@/lib/keys";
import { isSendKey } from "@/lib/send-key";

type QuestionProps = {
  turn: Turn;
  isLast: boolean;
  /** False while an answer is being written in this chat. */
  canEdit: boolean;
  /** Ask the changed question. Resolves to false if that isn't possible right now. */
  onEdit: (question: string) => Promise<boolean>;
  onPickModel: () => void;
};

/** What the user asked, in a bubble on the right, with buttons to copy and to change it. */
export function Question({ turn, isLast, canEdit, onEdit, onPickModel }: QuestionProps) {
  const { question, attachments, unsent } = turn;
  const [isEditing, setIsEditing] = useState(false);
  const editButtonRef = useRef<HTMLButtonElement>(null);

  return (
    <div>
      {attachments.length > 0 && <Attachments attachments={attachments} />}

      {isEditing || unsent ? (
        <QuestionEditor
          turn={turn}
          isLast={isLast}
          canSend={canEdit}
          onSend={async (text) => {
            if (await onEdit(text)) setIsEditing(false);
          }}
          onCancel={() => {
            setIsEditing(false);
            if (unsent) forgetEdit(turn.id);
            // The button comes back with the next picture. Until then there is nothing to focus.
            requestAnimationFrame(() => editButtonRef.current?.focus());
          }}
          onPickModel={onPickModel}
        />
      ) : (
        <>
          {question && (
            <p className="question">
              <span className="sr-only">You: </span>
              {question}
            </p>
          )}
          <div className="question-actions">
            {question && <CopyButton what="question" getText={() => question} />}
            <button ref={editButtonRef} type="button" className="button-text" disabled={!canEdit} onClick={() => setIsEditing(true)}>
              <Icon name="edit" />
              Edit<span className="sr-only"> question</span>
            </button>
          </div>
        </>
      )}
    </div>
  );
}

type QuestionEditorProps = {
  turn: Turn;
  isLast: boolean;
  canSend: boolean;
  onSend: (question: string) => Promise<void>;
  onCancel: () => void;
  onPickModel: () => void;
};

function QuestionEditor({ turn, isLast, canSend, onSend, onCancel, onPickModel }: QuestionEditorProps) {
  const [text, setText] = useState(turn.unsent?.question ?? turn.question);
  const [isSending, setIsSending] = useState(false);
  const [problem, setProblem] = useState(turn.unsent?.code && explainProblem(turn.unsent.code, "OmniChat"));
  const model = useChosenModel();
  const canSee = useCanSeePhotos(model);
  const isBlind = !canSee && turn.attachments.some(({ kind }) => kind === "photo");
  const isComplete = text.trim() !== "" || turn.attachments.length > 0;
  const isReady = canSend && isComplete && !isBlind && !isSending;

  async function send() {
    if (!isReady) return;
    setIsSending(true);
    setProblem(undefined);
    try {
      await onSend(text.trim());
    } catch (error) {
      setProblem(explainProblem(toApiError(error).code, "OmniChat"));
    }
    setIsSending(false);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Escape" && !event.nativeEvent.isComposing) onCancel();
    if (!isSendKey(event)) return;
    event.preventDefault();
    void send();
  }

  return (
    <div className="question-editor">
      <textarea
        ref={startAtEnd}
        rows={1}
        aria-label="Edit your question"
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={handleKeyDown}
      />
      {!isLast && <p className="text-sm text-muted">The questions and answers after this one will be removed.</p>}
      {isBlind && model && <BlindModelNotice model={model} onPickModel={onPickModel} />}
      <p role="alert" className="text-danger empty:hidden">
        {problem}
      </p>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className="button-quiet" onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="button-primary" disabled={!isReady} onClick={send}>
          Send
        </button>
      </div>
    </div>
  );
}

/** Start at the end of the text, where most changes are made, and with the buttons in view. */
function startAtEnd(field: HTMLTextAreaElement | null) {
  if (!field) return;
  // The field opens by itself if a change was not saved. By then, someone may be writing the next question.
  const active = document.activeElement;
  const isWritingElsewhere = active instanceof HTMLTextAreaElement && active.value !== "";
  if (!isWritingElsewhere) {
    field.focus({ preventScroll: true });
    field.setSelectionRange(field.value.length, field.value.length);
  }
  field.scrollTop = field.scrollHeight;
  // The chat itself scrolls to its last question when that changes. This comes after it.
  requestAnimationFrame(() => field.parentElement?.scrollIntoView({ block: "nearest" }));
}
