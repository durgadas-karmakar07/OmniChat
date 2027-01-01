"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";

import { addLink, toWebAddress } from "@/lib/attachments";

/** Asks for the address of a web page that the next question is about. */
export function LinkDialog({ onClose }: { onClose: () => void }) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [value, setValue] = useState("");
  const [hasProblem, setHasProblem] = useState(false);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const address = toWebAddress(value);
    if (!address) {
      setHasProblem(true);
      return;
    }
    addLink(address);
    dialogRef.current?.close();
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="link-dialog-title" className="dialog w-[min(28rem,calc(100%-2rem))] p-6 sm:p-8">
      <form onSubmit={handleSubmit} noValidate>
        <h2 id="link-dialog-title" className="text-2xl leading-tight font-semibold">
          Add a link
        </h2>
        <p className="mt-2 text-muted">The model gets the text of this page together with your question.</p>

        <label htmlFor="link-address" className="mt-6 block font-semibold">
          Address of the page
        </label>
        <input
          id="link-address"
          type="url"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="none"
          spellCheck={false}
          autoFocus
          placeholder="example.com/article"
          value={value}
          onChange={(event) => {
            setValue(event.target.value);
            setHasProblem(false);
          }}
          aria-invalid={hasProblem}
          aria-describedby="link-problem"
          className="field mt-2 w-full"
        />
        <p id="link-problem" role="alert" className="mt-4 text-danger empty:hidden">
          {hasProblem && "This isn't a web address. Copy it from the address bar of your browser."}
        </p>

        <div className="mt-8 flex flex-wrap items-center gap-3">
          <button type="submit" className="button-primary">
            Add
          </button>
          <button type="button" className="button-quiet" onClick={() => dialogRef.current?.close()}>
            Cancel
          </button>
        </div>
      </form>
    </dialog>
  );
}
