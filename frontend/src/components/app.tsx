"use client";

import { useEffect } from "react";

import { Chat } from "@/components/chat";
import { SignIn } from "@/components/sign-in";
import { wakeServer } from "@/lib/api";
import { useUser } from "@/lib/auth";

/** Shows the chat to people who are signed in, and the sign-in screen to everyone else. */
export function App() {
  const user = useUser();

  useEffect(() => {
    // The server can start while people sign in. If it doesn't, the first request tells them.
    wakeServer().catch(() => {});
  }, []);

  if (user === undefined) return <p className="loading-page">Loading…</p>;
  return user ? <Chat user={user} /> : <SignIn />;
}
