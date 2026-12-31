/** The name of the app, with its mark: an O that is the Earth with the sun behind its edge. */
export function Wordmark() {
  return (
    <p className="flex items-center gap-2.5 text-xl font-bold tracking-tight">
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6 shrink-0 fill-accent">
        <path
          fillRule="evenodd"
          d="M12 1a11 11 0 1 0 0 22 11 11 0 0 0 0-22zM10.7 5.1a8.2 8.2 0 1 1 0 16.4 8.2 8.2 0 0 1 0-16.4z"
        />
      </svg>
      {/* Anek keeps room below its letters, see globals.css. */}
      <span className="pt-[0.2em] leading-none">OmniChat</span>
    </p>
  );
}
