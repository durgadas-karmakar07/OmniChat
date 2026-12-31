"use client";

import { useEffect, useMemo } from "react";

import { Chat } from "@/components/chat";
import { Earth } from "@/components/earth";
import { SignIn } from "@/components/sign-in";
import { wakeServer } from "@/lib/api";
import { useUser } from "@/lib/auth";
import { isChatOpen, useChats } from "@/lib/chats";
import { useChosenModel } from "@/lib/keys";
import { getProvider } from "@/lib/providers";

/** Shows the chat to people who are signed in, and the sign-in screen to everyone else. */
export function App() {
  const user = useUser();
  const chats = useChats();
  const providerId = useChosenModel()?.provider;

  useEffect(() => {
    // The server can start while people sign in. If it doesn't, the first request tells them.
    wakeServer().catch(() => {});
  }, []);

  /** The home of the company that answers next. The Earth turns there. */
  const pin = useMemo(() => {
    if (!providerId) return undefined;
    const { name, home } = getProvider(providerId);
    return home && { ...home, label: `${name}, ${home.city}` };
  }, [providerId]);

  if (user === undefined) return <p className="loading-page">Loading…</p>;

  const screen = !user ? "sign-in" : chats && isChatOpen(chats) ? "chat" : "start";
  return (
    <>
      <Earth screen={screen} pin={user ? pin : undefined} />
      {user ? <Chat user={user} /> : <SignIn />}
    </>
  );
}
