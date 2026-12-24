"use client";

import { useState, useSyncExternalStore, type RefObject, type SubmitEvent } from "react";

// sessionStorage belongs to one browser tab. The key survives a refresh and is
// cleared when the tab is closed. It is never written anywhere else.
const STORAGE_KEY = "omnichat.groq-key";

const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

function storeKey(key: string | null) {
  if (key) sessionStorage.setItem(STORAGE_KEY, key);
  else sessionStorage.removeItem(STORAGE_KEY);
  listeners.forEach((listener) => listener());
}

/**
 * The saved Groq key, or null when there is none.
 *
 * It is undefined while the page loads, because the server that prepares the
 * first HTML cannot see what is stored in the browser.
 */
export function useGroqKey(): string | null | undefined {
  return useSyncExternalStore(
    subscribe,
    () => sessionStorage.getItem(STORAGE_KEY),
    () => undefined,
  );
}

/** Shows which key is in use, without revealing it. Click to change it. */
export function KeyTag({ apiKey, onClick }: { apiKey: string | null; onClick: () => void }) {
  return (
    <button
      type="button"
      className="key-tag"
      title={apiKey ? "Change your Groq key" : undefined}
      onClick={onClick}
    >
      {apiKey ? `Groq ••••${apiKey.slice(-4)}` : "Add your Groq key"}
    </button>
  );
}

type KeyDialogProps = {
  dialogRef: RefObject<HTMLDialogElement | null>;
  onSaved: () => void;
};

/** Asks for a Groq key. Open it with dialogRef.current.showModal(). */
export function KeyDialog({ dialogRef, onSaved }: KeyDialogProps) {
  const savedKey = useGroqKey();
  const [value, setValue] = useState("");
  const [problem, setProblem] = useState("");

  function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const key = value.trim();

    // The key travels in a request header, which only allows plain characters.
    // Checking here turns a bad paste into a clear message.
    if (!/^[\x21-\x7e]{20,}$/.test(key)) {
      setProblem("This doesn't look like a full API key. Copy it from Groq again and paste all of it.");
      return;
    }

    storeKey(key);
    dialogRef.current?.close();
    onSaved();
  }

  function handleRemove() {
    storeKey(null);
    dialogRef.current?.close();
  }

  // Runs however the dialog is closed, so a typed key never stays in the form.
  function handleClose() {
    setValue("");
    setProblem("");
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={handleClose}
      aria-labelledby="key-dialog-title"
      className="m-auto w-[min(30rem,calc(100%-2rem))] rounded-2xl bg-paper p-6 text-ink backdrop:bg-backdrop sm:p-8"
    >
      <form onSubmit={handleSubmit}>
        <h2 id="key-dialog-title" className="text-2xl leading-tight font-bold">
          {savedKey ? "Change your Groq key" : "Add your Groq key"}
        </h2>
        <p className="mt-2 text-muted">
          The key stays in this browser tab and is cleared when you close it. Each message carries it
          to Groq through the OmniChat server, which never saves it.
        </p>

        <label htmlFor="groq-key" className="mt-6 block font-semibold">
          API key
        </label>
        <input
          id="groq-key"
          type="password"
          autoComplete="off"
          placeholder="gsk_…"
          value={value}
          onChange={(event) => setValue(event.target.value)}
          aria-invalid={problem !== ""}
          aria-describedby="groq-key-problem"
          className="mt-2 w-full rounded-lg border border-line bg-field px-3 py-2.5 placeholder:text-muted"
        />
        <p id="groq-key-problem" role="alert" className="mt-2 text-danger empty:hidden">
          {problem}
        </p>
        <a
          href="https://console.groq.com/keys"
          target="_blank"
          rel="noopener noreferrer"
          className="mt-3 inline-block underline underline-offset-4"
        >
          Get a key from Groq
        </a>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button type="submit" className="button-primary">
            Save key
          </button>
          <button type="button" className="button-quiet" onClick={() => dialogRef.current?.close()}>
            Cancel
          </button>
          {savedKey && (
            <button type="button" className="button-quiet ml-auto text-danger" onClick={handleRemove}>
              Remove key
            </button>
          )}
        </div>
      </form>
    </dialog>
  );
}
