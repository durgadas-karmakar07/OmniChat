"use client";

import { useEffect, useRef, useState, type SubmitEvent } from "react";

import { ServerNotice } from "@/components/server-notice";
import { ApiError, explainProblem } from "@/lib/api";
import { connectKey, removeKey, useKeys } from "@/lib/keys";
import { getProvider, PROVIDERS, recognizeKey, type ProviderId } from "@/lib/providers";

type KeyDialogProps = {
  /** The company to start with, if the user already chose one. */
  initialProvider?: ProviderId;
  /** Called however the dialog is closed. */
  onClose: () => void;
};

/** Takes a key from any company, checks that it works and saves it for this tab. */
export function KeyDialog({ initialProvider, onClose }: KeyDialogProps) {
  const keys = useKeys();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [value, setValue] = useState("");
  const [picked, setPicked] = useState(initialProvider);
  const [isChecking, setIsChecking] = useState(false);
  const [problem, setProblem] = useState<{ text: string; details?: string }>();

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  const key = value.trim();
  // A key that names its own company wins, so it can never be sent to another one.
  const recognized = recognizeKey(key);
  const providerId = recognized?.id ?? picked;
  const provider = providerId && getProvider(providerId);
  const savedKey = providerId && keys?.[providerId];

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();

    // The key travels in a request header, which only allows plain characters.
    // Checking here turns a bad paste into a clear message.
    if (!/^[\x21-\x7e]{20,}$/.test(key)) {
      setProblem({ text: "This doesn't look like a full API key. Copy it again and paste all of it." });
      return;
    }
    if (!provider) {
      setProblem({ text: "Choose the company that this key is from." });
      return;
    }

    setIsChecking(true);
    setProblem(undefined);
    try {
      await connectKey(provider.id, key);
      dialogRef.current?.close();
    } catch (error) {
      const { code, details } = error instanceof ApiError ? error : new ApiError("interrupted");
      setProblem({ text: explainProblem(code, provider.name), details });
      setIsChecking(false);
    }
  }

  function handleRemove() {
    if (providerId) removeKey(providerId);
    dialogRef.current?.close();
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="key-dialog-title" className="dialog w-[min(34rem,calc(100%-2rem))] p-6 sm:p-8">
      <form onSubmit={handleSubmit}>
        <h2 id="key-dialog-title" className="text-2xl leading-tight font-semibold">
          {savedKey ? `Change your ${provider?.name} key` : "Add an API key"}
        </h2>
        <p className="mt-2 text-muted">
          The key stays in this browser tab and is cleared when you close it. The OmniChat server passes it on
          with each message and never saves it.
        </p>

        <label htmlFor="api-key" className="mt-6 block font-semibold">
          API key
        </label>
        <input
          id="api-key"
          type="password"
          autoComplete="off"
          autoFocus
          placeholder="Paste a key"
          value={value}
          onChange={(event) => {
            setValue(event.target.value);
            setProblem(undefined);
          }}
          aria-invalid={problem !== undefined}
          aria-describedby="key-problem"
          className="field mt-2 w-full"
        />

        <fieldset className="mt-6">
          <legend className="font-semibold">Company</legend>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {PROVIDERS.map(({ id, name }) => (
              <label key={id} className="choice">
                <input
                  type="radio"
                  name="company"
                  className="sr-only"
                  checked={providerId === id}
                  disabled={recognized !== undefined && recognized.id !== id}
                  onChange={() => {
                    setPicked(id);
                    setProblem(undefined);
                  }}
                />
                {name}
              </label>
            ))}
          </div>
        </fieldset>

        {provider && (
          <div className="mt-3">
            <p className="text-muted">{provider.about}</p>
            <a href={provider.keysUrl} target="_blank" rel="noopener noreferrer" className="underline underline-offset-4">
              Get a key from {provider.name}
            </a>
          </div>
        )}

        <div id="key-problem" role="alert" className="mt-4 empty:hidden">
          {problem && <p className="text-danger">{problem.text}</p>}
          {problem?.details && (
            <p className="mt-1 text-sm wrap-anywhere text-muted">
              {provider?.name} says: {problem.details}
            </p>
          )}
        </div>

        {isChecking && <ServerNotice />}

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button type="submit" className="button-primary" disabled={isChecking}>
            {isChecking ? "Checking…" : "Connect"}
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
