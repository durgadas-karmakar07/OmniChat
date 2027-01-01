import type { KeyboardEvent } from "react";

/** Whether this key press sends the message, instead of adding a line to it. */
export function isSendKey(event: KeyboardEvent): boolean {
  if (event.key !== "Enter" || event.shiftKey) return false;
  // While typing Hindi or another language through an input method, Enter picks a word.
  if (event.nativeEvent.isComposing) return false;
  // Phones have no Shift + Enter, so there Enter adds a line and the button sends.
  return !window.matchMedia("(pointer: coarse)").matches;
}
