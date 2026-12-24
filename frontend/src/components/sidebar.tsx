"use client";

import { Icon } from "@/components/icons";
import { KeyTag } from "@/components/key-tag";
import { openChat, type Chat } from "@/lib/chats";
import type { Keys } from "@/lib/keys";
import { PROVIDERS, type ProviderId } from "@/lib/providers";

type SidebarProps = {
  chats: Chat[];
  openId: string | null;
  keys: Keys;
  /** Opens the key dialog, for one company if it is given. */
  onEditKey: (provider?: ProviderId) => void;
};

// On a phone the sidebar is a popover. These make a button inside it close it again.
const closesSidebar = { popoverTarget: "sidebar", popoverTargetAction: "hide" } as const;

/** The list of chats and the saved keys. On a phone it slides in from the left. */
export function Sidebar({ chats, openId, keys, onEditKey }: SidebarProps) {
  const connected = PROVIDERS.filter(({ id }) => keys[id]);

  return (
    <aside id="sidebar" popover="auto" aria-label="Chats and keys" className="sidebar">
      <div className="flex min-h-10 items-center justify-between pl-2">
        <p className="wordmark text-2xl">OmniChat</p>
        <button type="button" className="button-icon md:hidden" aria-label="Close menu" {...closesSidebar}>
          <Icon name="close" />
        </button>
      </div>

      <button type="button" className="sidebar-item mt-4 font-semibold" onClick={() => openChat(null)} {...closesSidebar}>
        <Icon name="plus" />
        New chat
      </button>

      <nav aria-label="Chats" className="-mx-1 mt-4 min-h-28 flex-1 overflow-y-auto px-1">
        {chats.length === 0 ? (
          <p className="px-2 text-side-muted">Your chats will be listed here until you close this tab.</p>
        ) : (
          <ul>
            {chats.map(({ id, title, turns }) => (
              <li key={id}>
                <button
                  type="button"
                  className="sidebar-item"
                  aria-current={id === openId ? "page" : undefined}
                  onClick={() => openChat(id)}
                  {...closesSidebar}
                >
                  <span className="truncate">{title}</span>
                  {turns.at(-1)?.status === "writing" && <span className="ml-auto text-sm text-side-muted">Writing</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </nav>

      <section aria-label="Keys" className="mt-4">
        <ul className="flex flex-col items-start gap-2 px-1">
          {connected.map((provider) => (
            <li key={provider.id}>
              <KeyTag provider={provider} apiKey={keys[provider.id]} onClick={() => onEditKey(provider.id)} />
            </li>
          ))}
        </ul>
        <button type="button" className="sidebar-item mt-2" onClick={() => onEditKey()}>
          <Icon name="plus" />
          Add a key
        </button>
      </section>
    </aside>
  );
}
