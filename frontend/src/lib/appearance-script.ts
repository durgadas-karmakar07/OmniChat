/**
 * Shows day or night before the first picture of the page appears. Otherwise a night would begin
 * with a white flash.
 *
 * The functions are sent to the browser as text and run before the rest of the code is there. So
 * each of them can use nothing but what is inside it.
 */

export type Appearance = "day" | "night" | "system";

/** Where the browser keeps the choice. */
export const STORAGE_NAME = "omnichat.appearance";

export function readAppearance(storageName: string): Appearance {
  try {
    const saved = localStorage.getItem(storageName);
    return saved === "day" || saved === "night" ? saved : "system";
  } catch {
    // Some people don't let websites store anything.
    return "system";
  }
}

export function showAppearance(appearance: Appearance) {
  // globals.css does the rest.
  document.documentElement.dataset.appearance = appearance;

  // The bar of a phone's browser has a color for the day and one for the night. They come from
  // layout.tsx, each with a condition that says when it counts.
  document.querySelectorAll<HTMLMetaElement>("meta[name=theme-color]").forEach((color) => {
    const scheme = color.dataset.scheme || (color.media.includes("dark") ? "dark" : "light");
    color.dataset.scheme = scheme;
    if (appearance === "system") color.media = "(prefers-color-scheme: " + scheme + ")";
    else color.media = (appearance === "night") === (scheme === "dark") ? "all" : "not all";
  });
}

export const appearanceScript = `(${showAppearance})((${readAppearance})(${JSON.stringify(STORAGE_NAME)}))`;
