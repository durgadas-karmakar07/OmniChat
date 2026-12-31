"use client";

import type { KeyboardEvent, RefObject } from "react";

import { Icon } from "@/components/icons";
import { ModelName } from "@/components/model-name";
import type { ChosenModel } from "@/lib/keys";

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

/** The box at the bottom: the message, the model that will answer it, and Send. */
export function Composer(props: ComposerProps) {
  const { model, draft, isReady, isWriting, messageBoxRef } = props;
  const { onDraftChange, onSend, onStop, onPickModel, onAddKey } = props;

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey) return;
    // While typing Hindi or another language through an input method, Enter picks a word.
    if (event.nativeEvent.isComposing) return;
    // Phones have no Shift + Enter, so there Enter adds a line and the button sends.
    if (window.matchMedia("(pointer: coarse)").matches) return;

    event.preventDefault();
    onSend();
  }

  return (
    <div className="column">
      <div className="composer">
        <textarea
          ref={messageBoxRef}
          rows={1}
          aria-label="Message"
          placeholder={model ? `Message ${model.name}` : "Write a message"}
          value={draft}
          onChange={(event) => onDraftChange(event.target.value)}
          onKeyDown={handleKeyDown}
          className="field-sizing-content min-h-10 w-full resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-muted"
        />

        <div className="flex items-center gap-3">
          {model === null ? (
            <button type="button" className="key-tag" onClick={onAddKey}>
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
            <button type="button" className="button-primary ml-auto" onClick={onStop}>
              Stop
              <Icon name="stop" />
            </button>
          ) : (
            <button type="button" className="button-primary ml-auto" onClick={onSend} disabled={!isReady || !draft.trim()}>
              Send
              <Icon name="send" />
            </button>
          )}
        </div>
      </div>
      <p className="footnote">AI can make mistakes. Check important facts.</p>
    </div>
  );
}
