"use client";

import { useEffect, type KeyboardEvent, type RefObject } from "react";

import { AddMenu } from "@/components/add-menu";
import { BlindModelNotice } from "@/components/blind-model-notice";
import { Drafts, Refusals } from "@/components/drafts";
import { Icon } from "@/components/icons";
import { ModelName } from "@/components/model-name";
import { useDrafts } from "@/lib/attachments";
import { useDroppedFiles } from "@/lib/dropped-files";
import { loadModels, useCanSeePhotos, type ChosenModel } from "@/lib/keys";
import { isSendKey } from "@/lib/send-key";

type ComposerProps = {
  model: ChosenModel | null | undefined;
  draft: string;
  /** False while the open chat is still being loaded. */
  isReady: boolean;
  isWriting: boolean;
  messageBoxRef: RefObject<HTMLTextAreaElement | null>;
  onDraftChange: (draft: string) => void;
  onSend: () => void;
  onStop: () => void;
  onPickModel: () => void;
  onAddKey: () => void;
};

/** The message box: what was added, the message, the model that will answer it, and Send. */
export function Composer(props: ComposerProps) {
  const { model, draft, isReady, isWriting, messageBoxRef } = props;
  const { onDraftChange, onSend, onStop, onPickModel, onAddKey } = props;

  const { all: drafts, refusals } = useDrafts() ?? { all: [], refusals: [] };
  const { isDragging } = useDroppedFiles();
  const hasPhoto = drafts.some(({ kind }) => kind === "photo");
  const canSeePhotos = useCanSeePhotos(model);
  const isBlind = hasPhoto && !canSeePhotos;
  const isComplete = draft.trim() !== "" || drafts.length > 0;
  const isReading = drafts.some(({ saved }) => !saved);

  useEffect(() => {
    // The lists say which models can see.
    if (hasPhoto) loadModels();
  }, [hasPhoto]);

  function focusMessageBox() {
    // On a phone this would bring up the keyboard, which hides what was just added.
    if (window.matchMedia("(pointer: fine)").matches) messageBoxRef.current?.focus();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (!isSendKey(event)) return;
    event.preventDefault();
    onSend();
  }

  return (
    <div className="column">
      <div className="composer" data-is-dragging={isDragging || undefined}>
        {refusals.length > 0 && <Refusals refusals={refusals} />}
        {drafts.length > 0 && <Drafts drafts={drafts} />}
        {isBlind && model && <BlindModelNotice model={model} onPickModel={onPickModel} />}
        <textarea
          ref={messageBoxRef}
          rows={1}
          aria-label="Message"
          placeholder={model ? `Message ${model.name}` : "Write a message"}
          value={draft}
          onChange={(event) => onDraftChange(event.target.value)}
          onKeyDown={handleKeyDown}
          className="field-sizing-content block min-h-11 w-full resize-none bg-transparent px-3 pt-2.5 pb-1.5 outline-none placeholder:text-muted"
        />

        <div className="mt-1 flex items-center gap-1">
          <AddMenu onDone={focusMessageBox} />
          {model === null ? (
            <button type="button" className="button-primary" onClick={onAddKey}>
              <Icon name="key" />
              Add a key
            </button>
          ) : (
            model && (
              <button type="button" className="button-text min-w-0" onClick={onPickModel}>
                <span className="truncate">
                  <span className="sr-only">Choose a model. Now: </span>
                  <ModelName model={model} />
                </span>
                <Icon name="down" />
              </button>
            )
          )}

          {isWriting ? (
            <button type="button" className="button-send ml-auto *:fill-current" aria-label="Stop" title="Stop" onClick={onStop}>
              <Icon name="stop" />
            </button>
          ) : (
            <button
              type="button"
              className="button-send ml-auto"
              aria-label="Send"
              title="Send"
              onClick={onSend}
              disabled={!isReady || !isComplete || isReading || isBlind}
            >
              <Icon name="send" />
            </button>
          )}
        </div>
      </div>
      <p className="footnote">AI can make mistakes. Check important facts.</p>
    </div>
  );
}
