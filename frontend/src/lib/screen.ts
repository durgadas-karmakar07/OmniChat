/** Which screen a signed-in user sees. */

import { isChatOpen, openChat, useChats } from "@/lib/chats";
import { createStore } from "@/lib/store";

// The usage screen has an address of its own, so that Back, Forward and a refresh work without
// more code. Whatever opens it is a plain link to "#usage".
const USAGE = "#usage";

const store = createStore(() => {
  window.addEventListener("hashchange", () => store.set(window.location.hash));
  return window.location.hash;
});

export function useScreen(): "start" | "chat" | "usage" {
  const chats = useChats();
  if (store.useValue() === USAGE) return "usage";
  return chats && isChatOpen(chats) ? "chat" : "start";
}

/** Go to a chat, or to the start screen, from whichever screen the user is on. */
export function goToChat(id: string | null) {
  openChat(id);
  if (store.get() !== USAGE) return;
  window.location.hash = "";
  // The browser reports the new address a moment later. This way nobody has to wait for it.
  store.set("");
}
