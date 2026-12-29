"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { Composer } from "@/components/composer";
import { Globe } from "@/components/globe";
import { Icon } from "@/components/icons";
import { KeyDialog } from "@/components/key-dialog";
import { KeyTag } from "@/components/key-tag";
import { ModelPicker } from "@/components/model-picker";
import { Sidebar } from "@/components/sidebar";
import { TurnItem } from "@/components/turn-item";
import { wakeServer } from "@/lib/api";
import { ask, askAgain, openChat, stopAnswer, useChats, type Chat as ChatData } from "@/lib/chats";
import { useChosenModel, useKeys, type Keys } from "@/lib/keys";
import { getProvider, PROVIDERS, type ProviderId } from "@/lib/providers";

/** The whole app: the sidebar, the globe, and the chat in front of it. */
export function Chat() {
  const keys = useKeys();
  const chats = useChats();
  const model = useChosenModel();
  const [draft, setDraft] = useState("");
  const [keyDialog, setKeyDialog] = useState<{ provider?: ProviderId } | null>(null);
  const [isPickingModel, setIsPickingModel] = useState(false);
  const messageBoxRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    void wakeServer();
  }, []);

  const chat = chats?.all.find(({ id }) => id === chats.openId);
  const lastTurn = chat?.turns.at(-1);
  const isWriting = lastTurn?.status === "writing";
  const apiKey = model && keys?.[model.provider];

  const providerId = model?.provider;
  const pin = useMemo(() => {
    if (!providerId) return undefined;
    const { name, home } = getProvider(providerId);
    return home && { ...home, label: `${name}, ${home.city}` };
  }, [providerId]);

  function editKey(provider?: ProviderId) {
    setKeyDialog({ provider });
  }

  function send() {
    const question = draft.trim();
    if (!question || isWriting) return;
    if (!model || !apiKey) {
      // The message stays in its box until there is a key to send it with.
      editKey();
      return;
    }
    setDraft("");
    ask(question, model, apiKey);
  }

  return (
    <div className="flex h-dvh">
      <Sidebar chats={chats?.all ?? []} openId={chats?.openId ?? null} keys={keys ?? {}} onEditKey={editKey} />

      <div className="relative isolate flex min-w-0 flex-1 flex-col">
        <div className="absolute inset-0 -z-10 overflow-hidden">
          <Globe pin={pin} quiet={chat !== undefined} />
        </div>

        <header className="flex items-center justify-between px-3 py-2 md:hidden">
          <button type="button" className="button-icon" aria-label="Open menu" popoverTarget="sidebar">
            <Icon name="menu" />
          </button>
          <p className="wordmark truncate text-xl">{chat ? chat.title : "OmniChat"}</p>
          <button type="button" className="button-icon" aria-label="New chat" onClick={() => openChat(null)}>
            <Icon name="plus" />
          </button>
        </header>

        <main className="scroller motion-safe:scroll-smooth">
          {chat && (
            <Conversation
              key={chat.id}
              chat={chat}
              onAskAgain={() => (model && apiKey ? askAgain(chat, model, apiKey) : editKey())}
              onEditKey={editKey}
              onPickModel={() => setIsPickingModel(true)}
            />
          )}
          {keys && !chat && <Welcome keys={keys} modelName={model?.name} onEditKey={editKey} />}
        </main>

        <Composer
          model={model}
          draft={draft}
          isWriting={isWriting}
          messageBoxRef={messageBoxRef}
          onDraftChange={setDraft}
          onSend={send}
          onStop={() => chat && stopAnswer(chat.id)}
          onPickModel={() => setIsPickingModel(true)}
          onAddKey={() => editKey()}
        />
      </div>

      {/* Read out by screen readers, because they cannot see the text appear. */}
      <p role="status" className="sr-only">
        {isWriting && `${lastTurn?.model.name} is writing an answer.`}
        {lastTurn?.status === "finished" && "The answer is ready."}
      </p>

      {isPickingModel && (
        <ModelPicker
          onAddKey={() => editKey()}
          onClose={() => {
            setIsPickingModel(false);
            messageBoxRef.current?.focus();
          }}
        />
      )}
      {keyDialog && (
        <KeyDialog
          initialProvider={keyDialog.provider}
          onClose={() => {
            setKeyDialog(null);
            messageBoxRef.current?.focus();
          }}
        />
      )}
    </div>
  );
}

type ConversationProps = {
  chat: ChatData;
  onAskAgain: () => void;
  onEditKey: (provider: ProviderId) => void;
  onPickModel: () => void;
};

function Conversation({ chat, onAskAgain, onEditKey, onPickModel }: ConversationProps) {
  const { title, turns } = chat;
  const lastTurnRef = useRef<HTMLLIElement>(null);
  const isOpenRef = useRef(false);

  // Bring each new question to the top once. The answer then grows below it,
  // so the text never moves while someone is reading.
  useEffect(() => {
    // A chat that was just opened jumps there. After that, the page scrolls smoothly.
    const behavior = isOpenRef.current ? "auto" : "instant";
    isOpenRef.current = true;
    lastTurnRef.current?.scrollIntoView({ block: "start", behavior });
  }, [turns.length]);

  return (
    <>
      <h1 className="sr-only">{title}</h1>
      <ol className="column">
        {turns.map((turn, index) => {
          const isLast = index === turns.length - 1;
          return (
            <TurnItem
              key={index}
              ref={isLast ? lastTurnRef : undefined}
              turn={turn}
              isLast={isLast}
              onAskAgain={onAskAgain}
              onEditKey={onEditKey}
              onPickModel={onPickModel}
            />
          );
        })}
      </ol>
    </>
  );
}

type WelcomeProps = {
  keys: Keys;
  modelName?: string;
  onEditKey: (provider: ProviderId) => void;
};

/** What the page shows before the first question. */
function Welcome({ keys, modelName, onEditKey }: WelcomeProps) {
  return (
    <div className="welcome">
      <h1 className="display">One desk for every AI model</h1>
      <p className="mt-5 text-lg">
        {modelName
          ? `Ask ${modelName} anything. You can switch to another model in the middle of a chat, and it will know what was said before.`
          : "Bring your own API key from any of these companies and chat with all of its models. The key stays in this browser tab and is cleared when you close it."}
      </p>
      <ul className="mt-7 flex flex-wrap gap-2.5">
        {PROVIDERS.map((provider) => (
          <li key={provider.id}>
            <KeyTag provider={provider} apiKey={keys[provider.id]} onClick={() => onEditKey(provider.id)} />
          </li>
        ))}
      </ul>
    </div>
  );
}
