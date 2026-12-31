"use client";

import { useState, type SubmitEvent } from "react";

import { Globe } from "@/components/globe";
import {
  createAccount,
  explainSignInProblem,
  sendResetLink,
  signInWithGoogle,
  signInWithPassword,
} from "@/lib/auth";

/** The first screen: what OmniChat is, and the ways to sign in. */
export function SignIn() {
  const [isNew, setIsNew] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isBusy, setIsBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const [success, setSuccess] = useState<string>();

  /** Signing in replaces this screen by itself, so only the failures need handling here. */
  async function attempt(action: () => Promise<void>) {
    setProblem(undefined);
    setSuccess(undefined);
    try {
      await action();
    } catch (error) {
      setProblem(explainSignInProblem(error));
    }
  }

  async function handleSubmit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsBusy(true);
    await attempt(() => (isNew ? createAccount(email, password) : signInWithPassword(email, password)));
    setIsBusy(false);
  }

  function handleForgotten() {
    if (!email) {
      setProblem("Write your email address in the first box, then press this again.");
      return;
    }
    void attempt(async () => {
      await sendResetLink(email);
      // Whether that account exists is nobody else's business, so the text doesn't tell.
      setSuccess(`If ${email} has an account here, a link to choose a new password is on its way. Look in your spam folder too.`);
    });
  }

  return (
    <div className="relative isolate flex h-dvh flex-col">
      <div className="absolute inset-0 -z-10 overflow-hidden">
        <Globe quiet={false} />
      </div>

      <main className="scroller">
        <div className="welcome sign-in">
          <p className="wordmark mb-3 text-2xl">OmniChat</p>
          <h1 className="display">One desk for every AI model</h1>
          <p className="mt-4 text-lg">
            Chat with Claude, GPT, Gemini and more, using your own API keys. Your chats are saved, so you find them again on
            any device.
          </p>

          <div className="mt-6 max-w-sm">
            <button type="button" className="button-quiet w-full bg-sheet" onClick={() => void attempt(signInWithGoogle)}>
              <GoogleLogo />
              Continue with Google
            </button>

            <p className="divider">or</p>

            <form onSubmit={handleSubmit}>
              <label htmlFor="email" className="block font-semibold">
                Email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                className="field mt-1 w-full"
              />

              <label htmlFor="password" className="mt-3 block font-semibold">
                Password
              </label>
              <input
                id="password"
                type="password"
                autoComplete={isNew ? "new-password" : "current-password"}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                aria-describedby="sign-in-problem"
                className="field mt-1 w-full"
              />

              <p id="sign-in-problem" role="alert" className="mt-3 text-danger empty:hidden">
                {problem}
              </p>
              <p role="status" className="mt-3 empty:hidden">
                {success}
              </p>

              <button type="submit" className="button-primary mt-4 w-full" disabled={isBusy}>
                {isNew ? "Create account" : "Sign in"}
              </button>
            </form>

            <div className="mt-2 -ml-2.5 flex flex-wrap">
              <button type="button" className="button-text" onClick={() => setIsNew(!isNew)}>
                {isNew ? "I already have an account" : "Create an account"}
              </button>
              {!isNew && (
                <button type="button" className="button-text" onClick={handleForgotten}>
                  Forgot password?
                </button>
              )}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}

/** Google asks websites to show its logo unchanged on this button. */
function GoogleLogo() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true" className="size-[1.2em] shrink-0">
      <path
        fill="#EA4335"
        d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
      />
      <path
        fill="#4285F4"
        d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
      />
      <path
        fill="#FBBC05"
        d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
      />
      <path
        fill="#34A853"
        d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
      />
    </svg>
  );
}
