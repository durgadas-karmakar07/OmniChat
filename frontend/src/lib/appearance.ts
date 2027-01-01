/** Day, night, or whatever the computer is set to. Every browser keeps its own choice. */

import { readAppearance, showAppearance, STORAGE_NAME, type Appearance } from "@/lib/appearance-script";
import { createStore } from "@/lib/store";

const store = createStore<Appearance>(() => {
  window.addEventListener("storage", ({ key }) => {
    // Chosen in another tab, or the browser deleted everything that it had stored.
    if (key === STORAGE_NAME || key === null) apply(readAppearance(STORAGE_NAME));
  });
  return readAppearance(STORAGE_NAME);
});

export const useAppearance = store.useValue;

export function chooseAppearance(appearance: Appearance) {
  try {
    localStorage.setItem(STORAGE_NAME, appearance);
  } catch {
    // Then it counts until the page is closed.
  }
  apply(appearance);
}

function apply(appearance: Appearance) {
  showAppearance(appearance);
  store.set(appearance);
}
