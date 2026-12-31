"use client";

import type { User } from "firebase/auth";

import { Icon } from "@/components/icons";
import { KeyTag } from "@/components/key-tag";
import { ApiError, explainProblem } from "@/lib/api";
import { signOut } from "@/lib/auth";
import { loadChats, openChat, type Chat, type Chats } from "@/lib/chats";
import type { Keys } from "@/lib/keys";
import { PROVIDERS, type ProviderId } from "@/lib/providers";

type SidebarProps = {
  user: User;
  chats: Chats | undefined;
  keys: Keys;
  /** Opens the key dialog, for one company if it is given. */
  onEditKey: (provider?: ProviderId) => void;
  onDeleteChat: (chat: Chat) => void;
};

// On a phone the sidebar is a popover. These make a button inside it close it again.
const closesSidebar = { popoverTarget: "sidebar", popoverTargetAction: "hide" } as const;

/** The list of chats, the saved keys and the account. On a phone it slides in from the left. */
export function Sidebar({ user, chats, keys, onEditKey, onDeleteChat }: SidebarProps) {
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
        {chats && <ChatList chats={chats} onDeleteChat={onDeleteChat} />}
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

      <section aria-label="Account" className="account">
        <p className="min-w-0 flex-1 truncate" title={user.email ?? undefined}>
          {user.email}
        </p>
        <button type="button" className="button-text" onClick={() => void signOut()}>
          Sign out
        </button>
      </section>
    </aside>
  );
}

type ChatListProps = {
  chats: Chats;
  onDeleteChat: (chat: Chat) => void;
};

function ChatList({ chats: { all, openId, list }, onDeleteChat }: ChatListProps) {
  return (
    <>
      <ul>
        {all.map((chat) => (
          <li key={chat.id} className="chat-row">
            <button
              type="button"
              className="sidebar-item"
              aria-current={chat.id === openId ? "page" : undefined}
              onClick={() => openChat(chat.id)}
              {...closesSidebar}
            >
              <span className="truncate">{chat.title}</span>
              {chat.turns?.at(-1)?.status === "writing" && (
                <span className="ml-auto text-sm text-side-muted">Writing</span>
              )}
            </button>
            <button type="button" className="button-icon" aria-label={`Delete ${chat.title}`} onClick={() => onDeleteChat(chat)}>
              <Icon name="bin" />
            </button>
          </li>
        ))}
      </ul>

      {list === "loading" && <p className="px-2 text-side-muted">Loading your chats…</p>}
      {list === "loaded" && all.length === 0 && <p className="px-2 text-side-muted">Your chats will be listed here.</p>}
      {list instanceof ApiError && (
        <div role="alert" className="px-2">
          <p>Your chats couldn&apos;t be loaded. {explainProblem(list.code, "OmniChat")}</p>
          <button type="button" className="button-text -ml-2.5" onClick={() => void loadChats()}>
            <Icon name="retry" />
            Try again
          </button>
        </div>
      )}
    </>
  );
}
