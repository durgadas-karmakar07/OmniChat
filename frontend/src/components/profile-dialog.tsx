"use client";

import type { User } from "firebase/auth";
import { useEffect, useRef, useState, type ChangeEvent, type FormEvent } from "react";

import { Icon } from "@/components/icons";
import { Portrait } from "@/components/portrait";
import { ServerNotice } from "@/components/server-notice";
import { explainProblem, toApiError } from "@/lib/api";
import { chooseAppearance, useAppearance } from "@/lib/appearance";
import { signOut } from "@/lib/auth";
import { changeProfile, cutPhoto, getAccountName, loadProfile, useProfile } from "@/lib/profile";

const APPEARANCES = [
  { id: "day", name: "Day" },
  { id: "night", name: "Night" },
  { id: "system", name: "System" },
] as const;

/** The two things that are saved on the server. */
type Part = "name" | "photo";

type Message = { part: Part; text: string; isProblem?: boolean };

type ProfileDialogProps = {
  user: User;
  /** Called however the dialog is closed. */
  onClose: () => void;
};

/** The photo and the name of the user, day or night, and the way out. */
export function ProfileDialog({ user, onClose }: ProfileDialogProps) {
  const profile = useProfile(user);
  const appearance = useAppearance();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  /** What was typed. Until then, the field shows the name, even if that arrives late. */
  const [typedName, setTypedName] = useState<string>();
  const [saving, setSaving] = useState<Part>();
  const [message, setMessage] = useState<Message>();

  const name = typedName?.trim().replace(/\s+/g, " ");
  const isNewName = name !== undefined && name !== profile.name;

  useEffect(() => {
    dialogRef.current?.showModal();
    // The server may have been asleep or out of reach before.
    void loadProfile();
  }, []);

  async function save(part: Part, change: () => Promise<void>, outcome = "saved") {
    setSaving(part);
    setMessage(undefined);
    try {
      await change();
      setMessage({ part, text: `Your ${part} is ${outcome}.` });
    } catch (error) {
      setMessage({ part, text: explainProblem(toApiError(error).code, "OmniChat"), isProblem: true });
    }
    setSaving(undefined);
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!isNewName || saving) return;
    void save("name", async () => {
      await changeProfile({ name: name || null });
      setTypedName(undefined);
    });
  }

  function handleFile({ target }: ChangeEvent<HTMLInputElement>) {
    const file = target.files?.[0];
    // Otherwise the browser would not report it if the same photo is chosen again.
    target.value = "";
    if (file) void save("photo", async () => changeProfile({ photo: await cutPhoto(file) }));
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="profile-dialog-title" className="dialog w-[min(28rem,calc(100%-2rem))] p-6 sm:p-8">
      <div className="-mt-2 -mr-2 flex items-center justify-between gap-3">
        <h2 id="profile-dialog-title" className="pt-[0.2em] text-2xl leading-tight font-semibold">
          Your profile
        </h2>
        <button type="button" className="button-icon" aria-label="Close" onClick={() => dialogRef.current?.close()}>
          <Icon name="close" />
        </button>
      </div>

      <div className="mt-4 flex items-center gap-5">
        <Portrait profile={profile} isLarge />
        <div className="flex min-w-0 flex-wrap gap-2">
          <button type="button" className="button-quiet" disabled={saving !== undefined} onClick={() => fileRef.current?.click()}>
            {saving === "photo" ? "Saving…" : "Change photo"}
          </button>
          {profile.hasOwnPhoto && (
            <button
              type="button"
              className="button-text"
              disabled={saving !== undefined}
              onClick={() => save("photo", () => changeProfile({ photo: null }), "removed")}
            >
              Remove photo
            </button>
          )}
          <input ref={fileRef} type="file" accept="image/*" hidden aria-label="Photo" onChange={handleFile} />
        </div>
      </div>
      <Outcome message={message?.part === "photo" ? message : undefined} />
      {saving === "photo" && <ServerNotice />}

      <form onSubmit={handleSubmit} className="mt-6">
        <label htmlFor="profile-name" className="block font-semibold">
          Name
        </label>
        <div className="mt-2 flex gap-2">
          <input
            id="profile-name"
            autoComplete="name"
            maxLength={80}
            placeholder={getAccountName(user)}
            value={typedName ?? profile.name}
            onChange={(event) => {
              setTypedName(event.target.value);
              setMessage(undefined);
            }}
            className="field min-w-0 flex-1"
          />
          <button type="submit" className="button-primary" disabled={!isNewName || saving !== undefined}>
            {saving === "name" ? "Saving…" : "Save"}
          </button>
        </div>
      </form>

      <Outcome message={message?.part === "name" ? message : undefined} />
      {saving === "name" && <ServerNotice />}

      {user.email && (
        <div className="mt-5">
          <h3 className="font-semibold">Email</h3>
          <p className="wrap-anywhere text-muted">{user.email}</p>
        </div>
      )}

      <fieldset className="mt-5">
        <legend className="font-semibold">Appearance</legend>
        <div className="mt-2 grid grid-cols-3 gap-2">
          {APPEARANCES.map(({ id, name }) => (
            <label key={id} className="choice">
              <input type="radio" name="appearance" className="sr-only" checked={appearance === id} onChange={() => chooseAppearance(id)} />
              {name}
            </label>
          ))}
        </div>
      </fieldset>

      <button type="button" className="button-quiet mt-8" onClick={() => void signOut()}>
        Sign out
      </button>
    </dialog>
  );
}

/** Says below the thing that was saved how it went. Screen readers read it out. */
function Outcome({ message }: { message?: Message }) {
  return (
    <>
      <p role="status" className="mt-2 text-sm text-muted empty:hidden">
        {!message?.isProblem && message?.text}
      </p>
      <p role="alert" className="mt-2 text-danger empty:hidden">
        {message?.isProblem && message.text}
      </p>
    </>
  );
}
