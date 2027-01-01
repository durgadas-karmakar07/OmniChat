"use client";

import { useState } from "react";

import { Icon } from "@/components/icons";

type CopyButtonProps = {
  /** What it copies, for people who can't see what the button is next to. */
  what?: string;
  getText: () => string;
};

/** Copies text, and says so for a moment. The text is only looked up when it is needed. */
export function CopyButton({ what, getText }: CopyButtonProps) {
  const [result, setResult] = useState<"Copied" | "Couldn't copy" | null>(null);

  async function copy() {
    try {
      await navigator.clipboard.writeText(getText());
      setResult("Copied");
    } catch {
      setResult("Couldn't copy");
    }
    setTimeout(() => setResult(null), 2000);
  }

  return (
    <button type="button" className="button-text" onClick={copy}>
      <Icon name={result === "Copied" ? "check" : "copy"} />
      <span aria-live="polite">{result ?? "Copy"}</span>
      {what && !result && <span className="sr-only">{what}</span>}
    </button>
  );
}
