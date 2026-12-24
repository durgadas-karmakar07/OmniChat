import type { Provider } from "@/lib/providers";

type KeyTagProps = {
  provider: Provider;
  /** The saved key. Only its last four characters are shown. */
  apiKey?: string;
  onClick: () => void;
};

/** A brass tag for one company: solid when its key is here, an outline when it is not. */
export function KeyTag({ provider, apiKey, onClick }: KeyTagProps) {
  return (
    <button
      type="button"
      className={apiKey ? "key-tag" : "key-tag key-tag-empty"}
      title={apiKey ? `Change your ${provider.name} key` : `Add a key for ${provider.name}`}
      onClick={onClick}
    >
      {provider.name}
      {apiKey && <span className="font-normal"> ••••{apiKey.slice(-4)}</span>}
    </button>
  );
}
