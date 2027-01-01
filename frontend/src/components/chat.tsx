"use client";

import type { User } from "firebase/auth";
import { useEffect, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { ChatsProblem } from "@/components/chats-problem";
import { Composer } from "@/components/composer";
import { DeleteDialog } from "@/components/delete-dialog";
import { Icon } from "@/components/icons";
import { KeyDialog } from "@/components/key-dialog";
import { ModelPicker } from "@/components/model-picker";
import { ProfileDialog } from "@/components/profile-dialog";
import { ServerNotice } from "@/components/server-notice";
import { Sidebar } from "@/components/sidebar";
import { TurnItem } from "@/components/turn-item";
import { Usage } from "@/components/usage";
import { Wordmark } from "@/components/wordmark";
import { ApiError, explainProblem } from "@/lib/api";
import { takeDrafts, useDrafts } from "@/lib/attachments";
import {
  ask,
  askAgain,
  editQuestion,
  loadChats,
  openChat,
  stopAnswer,
  useChats,
  type Chat as ChatData,
  type Turn,
} from "@/lib/chats";
import { useCanSeePhotos, useChosenModel, useKeys } from "@/lib/keys";
import { loadRates } from "@/lib/money";
import type { ProviderId } from "@/lib/providers";
import { goToChat, useScreen } from "@/lib/screen";

/** The whole app for a signed-in user: the start screen, a chat or the usage, and the hidden sidebar. */
export function Chat({ user }: { user: User }) {
  const keys = useKeys();
  const chats = useChats();
  const model = useChosenModel();
  const screen = useScreen();
  const [draft, setDraft] = useState("");
  const [keyDialog, setKeyDialog] = useState<{ provider?: ProviderId } | null>(null);
  const [isPickingModel, setIsPickingModel] = useState(false);
  const [isProfileOpen, setIsProfileOpen] = useState(false);
  const [chatToDelete, setChatToDelete] = useState<ChatData | null>(null);
  const messageBoxRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    void loadChats();
    void loadRates();
  }, []);

  const chat = chats?.all.find(({ id }) => id === chats.openId);
  const isLoadingChat = screen === "chat" && !chat?.turns;
  const lastTurn = chat?.turns?.at(-1);
  const isWriting = lastTurn?.status === "writing";
  const apiKey = model && keys?.[model.provider];
  const drafts = useDrafts()?.all ?? [];
  const hasPhoto = drafts.some(({ kind }) => kind === "photo");
  const canSeePhotos = useCanSeePhotos(model);

  function editKey(provider?: ProviderId) {
    setKeyDialog({ provider });
  }

  function startChat() {
    // The usage screen has no message box, so the start screen has to be there first.
    flushSync(() => goToChat(null));
    focusMessageBox();
  }

  /** Ready to type. On a phone this would bring up the keyboard, which hides half of the page. */
  function focusMessageBox() {
    if (window.matchMedia("(pointer: fine)").matches) messageBoxRef.current?.focus();
  }

  function send() {
    const question = draft.trim();
    if ((!question && drafts.length === 0) || isWriting || isLoadingChat) return;
    // Send is not available either until everything is read, and a model that can see is chosen.
    if (drafts.some(({ saved }) => !saved) || (hasPhoto && !canSeePhotos)) return;
    if (!model || !apiKey) {
      // The message stays in its box until there is a key to send it with.
      editKey();
      return;
    }
    setDraft("");
    ask(question, takeDrafts(), model, apiKey);
  }

  async function edit(chat: ChatData, turnId: string, question: string): Promise<boolean> {
    if (!model || !apiKey) {
      editKey();
      return false;
    }
    const isSent = await editQuestion(chat, turnId, question, model, apiKey);
    if (isSent) focusMessageBox();
    return isSent;
  }

  return (
    <div className="page" data-screen={screen}>
      <header className="topbar">
        <button type="button" className="button-icon" aria-label="Open menu" popoverTarget="sidebar">
          <Icon name="menu" />
        </button>
        {screen === "usage" ? (
          <h1 ref={focus} tabIndex={-1} className="pt-[0.2em] font-semibold outline-none">
            Usage
          </h1>
        ) : chat ? (
          <h1 className="min-w-0 truncate pt-[0.2em] font-semibold">{chat.title}</h1>
        ) : (
          <Wordmark />
        )}
        <div className="ml-auto flex shrink-0">
          {screen === "usage" && (
            <a href="#" className="button-icon" aria-label="Close">
              <Icon name="close" />
            </a>
          )}
          {screen === "chat" && (
            <button type="button" className="button-text" onClick={startChat}>
              <Icon name="plus" />
              <span className="max-sm:sr-only">New chat</span>
            </button>
          )}
        </div>
      </header>

      <Sidebar
        user={user}
        chats={chats}
        keys={keys ?? {}}
        onStartChat={startChat}
        onEditKey={editKey}
        onDeleteChat={setChatToDelete}
        onOpenProfile={() => setIsProfileOpen(true)}
      />

      {screen === "usage" ? (
        <Usage onEditKey={editKey} />
      ) : (
        <>
          <main className="scroller motion-safe:scroll-smooth">
            {isLoadingChat && (
              <div className="column py-4">
                {chat?.problem ? (
                  <div role="alert">
                    <p className="text-danger">{explainProblem(chat.problem.code, "OmniChat")}</p>
                    <button type="button" className="button-text -ml-3" onClick={() => openChat(chat.id)}>
                      <Icon name="retry" />
                      Try again
                    </button>
                  </div>
                ) : (
                  <p className="text-muted motion-safe:animate-pulse">Loading this chat…</p>
                )}
              </div>
            )}
            {chat?.turns && (
              <Conversation
                key={chat.id}
                turns={chat.turns}
                isWriting={isWriting}
                onEdit={(turnId, question) => edit(chat, turnId, question)}
                onAskAgain={() => (model && apiKey ? askAgain(chat, model, apiKey) : editKey())}
                onEditKey={editKey}
                onPickModel={() => setIsPickingModel(true)}
              />
            )}
            {keys && screen === "start" && <Welcome modelName={model?.name} />}
          </main>

          <div className="column">
            <ServerNotice />
            {chats?.list instanceof ApiError && <ChatsProblem problem={chats.list} />}
          </div>
          <Composer
            model={model}
            draft={draft}
            isReady={!isLoadingChat}
            isWriting={isWriting}
            messageBoxRef={messageBoxRef}
            onDraftChange={setDraft}
            onSend={send}
            onStop={() => chat && stopAnswer(chat.id)}
            onPickModel={() => setIsPickingModel(true)}
            onAddKey={() => editKey()}
          />
        </>
      )}

      {/* Read out by screen readers, because they cannot see the text appear. */}
      <p role="status" className="sr-only">
        {isWriting && `${lastTurn?.model.name} is writing an answer.`}
        {lastTurn?.status === "finished" && "The answer is ready."}
      </p>

      {isPickingModel && (
        <ModelPicker
          hasPhoto={hasPhoto || hasPhotos(chat)}
          onAddKey={() => editKey()}
          onClose={() => {
            setIsPickingModel(false);
            messageBoxRef.current?.focus();
          }}
        />
      )}
      {chatToDelete && (
        <DeleteDialog
          chat={chatToDelete}
          onClose={() => {
            setChatToDelete(null);
            messageBoxRef.current?.focus();
          }}
        />
      )}
      {isProfileOpen && (
        <ProfileDialog
          user={user}
          onClose={() => {
            setIsProfileOpen(false);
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

/** Tells screen readers where they are, when a link has replaced most of the page. */
function focus(element: HTMLElement | null) {
  element?.focus();
}

/** Photos from earlier in a chat go along with every question, so they matter for the next model. */
function hasPhotos(chat?: ChatData): boolean {
  return Boolean(chat?.turns?.some(({ attachments }) => attachments.some(({ kind }) => kind === "photo")));
}

type ConversationProps = {
  turns: Turn[];
  isWriting: boolean;
  onEdit: (turnId: string, question: string) => Promise<boolean>;
  onAskAgain: () => void;
  onEditKey: (provider: ProviderId) => void;
  onPickModel: () => void;
};

function Conversation({ turns, isWriting, onEdit, onAskAgain, onEditKey, onPickModel }: ConversationProps) {
  const lastTurnRef = useRef<HTMLLIElement>(null);
  const isOpenRef = useRef(false);
  const lastQuestion = turns.at(-1)?.question;

  // Bring each new question to the top once. The answer then grows below it,
  // so the text never moves while someone is reading.
  useEffect(() => {
    // A chat that was just opened jumps there. After that, the page scrolls smoothly.
    const behavior = isOpenRef.current ? "auto" : "instant";
    isOpenRef.current = true;
    lastTurnRef.current?.scrollIntoView({ block: "start", behavior });
    // A question that was changed counts as new.
  }, [turns.length, lastQuestion]);

  return (
    <ol className="column">
      {turns.map((turn, index) => {
        const isLast = index === turns.length - 1;
        return (
          <TurnItem
            key={turn.id}
            ref={isLast ? lastTurnRef : undefined}
            turn={turn}
            isLast={isLast}
            isWriting={isWriting}
            onEdit={(question) => onEdit(turn.id, question)}
            onAskAgain={onAskAgain}
            onEditKey={onEditKey}
            onPickModel={onPickModel}
          />
        );
      })}
    </ol>
  );
}

/** What the page shows before the first question. */
function Welcome({ modelName }: { modelName?: string }) {
  return (
    <div className="welcome">
      <h1 className="display">Ask any AI model</h1>
      <p className="mt-3 text-lg text-balance text-muted">
        {modelName
          ? `${modelName} answers next. You can switch models in the middle of a chat.`
          : "First add your own API key from any AI company."}
      </p>
    </div>
  );
}
