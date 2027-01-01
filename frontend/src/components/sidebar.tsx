"use client";

import type { User } from "firebase/auth";
import { useEffect } from "react";

import { ChatsProblem } from "@/components/chats-problem";
import { Icon } from "@/components/icons";
import { Portrait } from "@/components/portrait";
import { Wordmark } from "@/components/wordmark";
import { ApiError } from "@/lib/api";
import type { Chat, Chats } from "@/lib/chats";
import type { Keys } from "@/lib/keys";
import { loadProfile, useProfile } from "@/lib/profile";
import { PROVIDERS, type ProviderId } from "@/lib/providers";
import { goToChat, useScreen } from "@/lib/screen";

type SidebarProps = {
  user: User;
  chats: Chats | undefined;
  keys: Keys;
  onStartChat: () => void;
  /** Opens the key dialog, for one company if it is given. */
  onEditKey: (provider?: ProviderId) => void;
  onDeleteChat: (chat: Chat) => void;
  onOpenProfile: () => void;
};

// The sidebar is a popover, so the browser closes it on Escape and on a click beside it.
// These make a button inside it do the same.
const closesSidebar = { popoverTarget: "sidebar", popoverTargetAction: "hide" } as const;

/** The list of chats, the saved keys and the account. It is hidden until "Open menu" calls it. */
export function Sidebar({ user, chats, keys, onStartChat, onEditKey, onDeleteChat, onOpenProfile }: SidebarProps) {
  const connected = PROVIDERS.filter(({ id }) => keys[id]);
  const isUsageOpen = useScreen() === "usage";
  const profile = useProfile(user);

  useEffect(() => {
    void loadProfile();
  }, []);

  return (
    <aside id="sidebar" popover="auto" aria-label="Chats and keys" className="sidebar">
      {/* This button is where "Open menu" was, so pressing the same spot again closes the sidebar. */}
      <div className="flex shrink-0 items-center gap-2">
        <button type="button" className="button-icon" aria-label="Close menu" {...closesSidebar}>
          <Icon name="close" />
        </button>
        <Wordmark />
      </div>

      <button type="button" className="sidebar-item mt-3 shrink-0 font-semibold" onClick={onStartChat} {...closesSidebar}>
        <Icon name="plus" />
        New chat
      </button>

      <nav aria-label="Chats" className="-mx-1 mt-3 min-h-28 flex-1 overflow-y-auto px-1">
        {chats && <ChatList chats={chats} openId={isUsageOpen ? null : chats.openId} onDeleteChat={onDeleteChat} />}
      </nav>

      <section aria-label="Keys" className="mt-3 border-t border-hairline pt-3">
        <ul>
          {connected.map(({ id, name }) => (
            <li key={id}>
              <button type="button" className="sidebar-item" title={`Change your ${name} key`} onClick={() => onEditKey(id)}>
                <Icon name="key" />
                {name}
                <span className="ml-auto text-muted">••••{keys[id]?.slice(-4)}</span>
              </button>
            </li>
          ))}
        </ul>
        <button type="button" className="sidebar-item" onClick={() => onEditKey()}>
          <Icon name="plus" />
          Add a key
        </button>
      </section>

      <section aria-label="Account" className="mt-3 flex items-center gap-1 border-t border-hairline pt-3">
        <button type="button" className="sidebar-item min-w-0 flex-1" title="Open your profile" onClick={onOpenProfile} {...closesSidebar}>
          <Portrait profile={profile} />
          <span className="truncate">{profile.name}</span>
        </button>
        {/* Only a button can have a popoverTarget, so this link closes the sidebar itself. */}
        <a
          href="#usage"
          className="button-text shrink-0"
          aria-current={isUsageOpen ? "page" : undefined}
          onClick={({ currentTarget }) => currentTarget.closest<HTMLElement>("[popover]")?.hidePopover()}
        >
          <Icon name="usage" />
          Usage
        </a>
      </section>

      <p className="mt-1 pl-3 text-sm text-muted">Earth pictures: NASA Earth Observatory</p>
    </aside>
  );
}

type ChatListProps = {
  chats: Chats;
  /** The chat on the screen, if there is one. */
  openId: string | null;
  onDeleteChat: (chat: Chat) => void;
};

function ChatList({ chats: { all, list }, openId, onDeleteChat }: ChatListProps) {
  return (
    <>
      <ul className="space-y-0.5">
        {all.map((chat) => (
          <li key={chat.id} className="chat-row">
            <button
              type="button"
              className="sidebar-item"
              aria-current={chat.id === openId ? "page" : undefined}
              onClick={() => goToChat(chat.id)}
              {...closesSidebar}
            >
              <span className="truncate">{chat.title}</span>
              {chat.turns?.at(-1)?.status === "writing" && <span className="ml-auto text-sm text-muted">Writing</span>}
            </button>
            <button type="button" className="button-icon" aria-label={`Delete ${chat.title}`} onClick={() => onDeleteChat(chat)}>
              <Icon name="bin" />
            </button>
          </li>
        ))}
      </ul>

      {list === "loading" && <p className="px-3 text-muted">Loading your chats…</p>}
      {list === "loaded" && all.length === 0 && <p className="px-3 text-muted">Your chats will be listed here.</p>}
      {list instanceof ApiError && <ChatsProblem problem={list} />}
    </>
  );
}
