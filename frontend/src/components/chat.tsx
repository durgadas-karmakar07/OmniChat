"use client";

import { useEffect, useRef, useState, type KeyboardEvent, type Ref } from "react";

import { KeyDialog, KeyTag, useGroqKey } from "@/components/key-dialog";
import { Markdown } from "@/components/markdown";
import { ChatError, streamChat, type ChatMessage } from "@/lib/stream";

const MODELS = [
  { id: "openai/gpt-oss-20b", name: "GPT-OSS 20B" },
  { id: "openai/gpt-oss-120b", name: "GPT-OSS 120B" },
];

/** One question together with its answer. */
type Turn = {
  question: string;
  answer: string;
  modelName: string;
  status: "writing" | "finished" | "stopped" | "failed";
  usage?: { input: number; output: number };
  errorCode?: string;
};

const ERROR_TEXT: Record<string, string> = {
  server_unreachable: "The OmniChat server isn't responding. Check that the backend is running, then try again.",
  invalid_key: "Groq didn't accept this key. Change it, then try again.",
  rate_limited: "This key has reached its Groq rate limit. Wait a minute, then try again.",
  model_not_found: "This key can't use this model. Choose another one next to the message box, then try again.",
  bad_request: "Groq couldn't process this chat. It may be too long for the model. Refresh the page to start a new one.",
  provider_error: "Groq had a problem and couldn't finish this answer. Try again in a moment.",
  interrupted: "The connection dropped before the answer was finished.",
};

/** The whole conversation in the shape the API expects, ending with the new question. */
function toMessages(earlier: Turn[], question: string): ChatMessage[] {
  const messages: ChatMessage[] = earlier.flatMap((turn) => [
    { role: "user", content: turn.question },
    { role: "assistant", content: turn.answer },
  ]);
  messages.push({ role: "user", content: question });

  // An answer that was stopped or failed early can be empty, and the API rejects empty messages.
  return messages.filter((message) => message.content !== "");
}

/** The chat screen: it holds the conversation and sends each question. */
export function Chat() {
  const apiKey = useGroqKey();
  const [model, setModel] = useState(MODELS[0]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");

  const keyDialogRef = useRef<HTMLDialogElement>(null);
  const messageBoxRef = useRef<HTMLTextAreaElement>(null);
  const lastTurnRef = useRef<HTMLLIElement>(null);
  const requestRef = useRef<AbortController>(null);

  const isWriting = turns.at(-1)?.status === "writing";
  const tokensUsed = turns.reduce(
    (total, { usage }) => total + (usage ? usage.input + usage.output : 0),
    0,
  );

  // Bring each new question to the top once. The answer then grows below it,
  // so the text never moves while someone is reading.
  useEffect(() => {
    lastTurnRef.current?.scrollIntoView({ block: "start" });
  }, [turns.length]);

  function openKeyDialog() {
    keyDialogRef.current?.showModal();
  }

  function updateLastTurn(change: (turn: Turn) => Partial<Turn>) {
    setTurns((all) => all.map((turn, i) => (i === all.length - 1 ? { ...turn, ...change(turn) } : turn)));
  }

  async function ask(question: string, earlier: Turn[]) {
    if (!apiKey) {
      openKeyDialog();
      return;
    }

    const request = new AbortController();
    requestRef.current = request;
    setTurns([...earlier, { question, answer: "", modelName: model.name, status: "writing" }]);

    try {
      await streamChat(
        { model: model.id, messages: toMessages(earlier, question) },
        apiKey,
        (event) => {
          if (event.type === "token") {
            updateLastTurn((turn) => ({ answer: turn.answer + event.text }));
          } else {
            updateLastTurn(() => ({ usage: { input: event.input, output: event.output } }));
          }
        },
        request.signal,
      );
      updateLastTurn(() => ({ status: "finished" }));
    } catch (error) {
      if (request.signal.aborted) {
        updateLastTurn(() => ({ status: "stopped" }));
      } else {
        const errorCode = error instanceof ChatError ? error.code : "interrupted";
        updateLastTurn(() => ({ status: "failed", errorCode }));
      }
    }
  }

  function send() {
    const question = draft.trim();
    if (!question || isWriting) return;
    // Without a key, ask() opens the key dialog instead. Keep the text for afterwards.
    if (apiKey) setDraft("");
    ask(question, turns);
  }

  function retry() {
    const lastTurn = turns.at(-1);
    if (lastTurn) ask(lastTurn.question, turns.slice(0, -1));
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key !== "Enter" || event.shiftKey) return;
    // While typing Hindi or another language through an input method, Enter picks a word.
    if (event.nativeEvent.isComposing) return;
    // Phones have no Shift + Enter, so there Enter adds a line and the button sends.
    if (window.matchMedia("(pointer: coarse)").matches) return;

    event.preventDefault();
    send();
  }

  return (
    <div className="page">
      <header className="row items-center py-4 max-md:flex max-md:justify-between">
        <h1 className="aside text-xl font-bold">OmniChat</h1>
        <div className="content min-h-10">
          {(apiKey || (apiKey === null && turns.length > 0)) && (
            <KeyTag apiKey={apiKey} onClick={openKeyDialog} />
          )}
        </div>
      </header>

      <main className="scroller motion-safe:scroll-smooth">
        {turns.length === 0 ? (
          <Welcome apiKey={apiKey} modelName={model.name} onAddKey={openKeyDialog} />
        ) : (
          <ol>
            {turns.map((turn, index) => {
              const isLast = index === turns.length - 1;
              return (
                <TurnItem
                  key={index}
                  ref={isLast ? lastTurnRef : undefined}
                  turn={turn}
                  onChangeKey={openKeyDialog}
                  onRetry={isLast ? retry : undefined}
                />
              );
            })}
          </ol>
        )}
      </main>

      <div className="row py-4">
        <div className="aside max-md:mb-2">
          <select
            aria-label="Model"
            value={model.id}
            onChange={(event) => setModel(MODELS.find(({ id }) => id === event.target.value) ?? MODELS[0])}
            className="field-sizing-content rounded-md bg-transparent py-1"
          >
            {MODELS.map(({ id, name }) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          {tokensUsed > 0 && (
            <p className="text-balance text-muted">{tokensUsed.toLocaleString()} tokens in this chat</p>
          )}
        </div>

        <div className="content">
          <div className="flex items-end gap-2 rounded-2xl border border-line bg-field p-2 focus-within:border-ink">
            <textarea
              ref={messageBoxRef}
              rows={1}
              aria-label="Message"
              placeholder={`Message ${model.name}`}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={handleKeyDown}
              className="field-sizing-content max-h-[40dvh] min-h-10 flex-1 resize-none bg-transparent px-2 py-1.5 outline-none placeholder:text-muted"
            />
            {isWriting ? (
              <button type="button" className="button-primary" onClick={() => requestRef.current?.abort()}>
                Stop
              </button>
            ) : (
              <button type="button" className="button-primary" onClick={send} disabled={!draft.trim()}>
                Send
              </button>
            )}
          </div>
          <p className="mt-2 text-sm text-muted pointer-coarse:hidden">
            Enter sends your message. Shift + Enter adds a line.
          </p>
        </div>
      </div>

      {/* Read out by screen readers, because they cannot see the text appear. */}
      <p role="status" className="sr-only">
        {isWriting && `${model.name} is writing an answer.`}
        {turns.at(-1)?.status === "finished" && "The answer is ready."}
      </p>

      <KeyDialog dialogRef={keyDialogRef} onSaved={() => messageBoxRef.current?.focus()} />
    </div>
  );
}

type WelcomeProps = {
  apiKey: string | null | undefined;
  modelName: string;
  onAddKey: () => void;
};

/** What the page shows before the first question. */
function Welcome({ apiKey, modelName, onAddKey }: WelcomeProps) {
  return (
    <div className="row pt-[12vh] pb-8">
      <div className="content">
        <h2 className="max-w-[16ch] text-5xl leading-[1.05] font-bold text-balance sm:text-6xl">
          Chat with Groq models using your own key
        </h2>

        {apiKey === null && (
          <>
            <p className="mt-6 max-w-[34rem] text-lg">
              The key stays in this browser tab and is cleared when you close it. The OmniChat server never
              saves it.
            </p>
            <div className="mt-8 text-lg">
              <KeyTag apiKey={null} onClick={onAddKey} />
            </div>
          </>
        )}

        {apiKey && (
          <p className="mt-6 max-w-[34rem] text-lg">
            Ask a question, paste some code, or describe something you want written. {modelName} will answer,
            and you can switch models next to the message box.
          </p>
        )}
      </div>
    </div>
  );
}

type TurnItemProps = {
  turn: Turn;
  onChangeKey: () => void;
  /** Only the last turn can be tried again. */
  onRetry?: () => void;
  ref?: Ref<HTMLLIElement>;
};

/** One question and its answer, with who is speaking beside each. */
function TurnItem({ turn, onChangeKey, onRetry, ref }: TurnItemProps) {
  const { question, answer, modelName, status, usage, errorCode } = turn;

  return (
    <li ref={ref} className="turn">
      <div className="row">
        <p className="aside">You</p>
        <p className="content text-xl leading-snug font-semibold wrap-anywhere whitespace-pre-wrap">
          {question}
        </p>
      </div>

      <div className="row mt-6" aria-busy={status === "writing"}>
        <div className="aside max-md:mb-1">
          <p>{modelName}</p>
          {usage && (
            <p className="text-muted">
              <span className="inline-block">{usage.input.toLocaleString()} tokens read,</span>{" "}
              <span className="inline-block">{usage.output.toLocaleString()} written</span>
            </p>
          )}
        </div>

        <div className="content space-y-4">
          {answer && <Markdown text={answer} />}
          {status === "writing" && !answer && <p className="text-muted">Thinking…</p>}
          {status === "stopped" && <p className="text-muted">You stopped this answer.</p>}
          {status === "failed" && (
            <div role="alert">
              <p className="text-danger">{ERROR_TEXT[errorCode ?? ""] ?? ERROR_TEXT.provider_error}</p>
              {onRetry && (
                <div className="mt-3 flex gap-3">
                  {errorCode === "invalid_key" && (
                    <button type="button" className="button-quiet" onClick={onChangeKey}>
                      Change key
                    </button>
                  )}
                  <button type="button" className="button-quiet" onClick={onRetry}>
                    Try again
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </li>
  );
}
