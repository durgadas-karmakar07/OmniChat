"use client";

import { useEffect, useRef, useState } from "react";

import { ServerNotice } from "@/components/server-notice";
import { ApiError, explainProblem } from "@/lib/api";
import { deleteChat, type Chat } from "@/lib/chats";

type DeleteDialogProps = {
  chat: Chat;
  /** Called however the dialog is closed. */
  onClose: () => void;
};

/** Asks before a chat is deleted, because nobody can bring it back. */
export function DeleteDialog({ chat, onClose }: DeleteDialogProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const [problem, setProblem] = useState<string>();

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  async function handleDelete() {
    setIsDeleting(true);
    setProblem(undefined);
    try {
      await deleteChat(chat.id);
      dialogRef.current?.close();
    } catch (error) {
      setProblem(explainProblem(error instanceof ApiError ? error.code : "server_unreachable", "OmniChat"));
      setIsDeleting(false);
    }
  }

  return (
    <dialog ref={dialogRef} onClose={onClose} aria-labelledby="delete-dialog-title" className="dialog w-[min(28rem,calc(100%-2rem))] p-6 sm:p-8">
      <h2 id="delete-dialog-title" className="text-2xl leading-tight font-semibold">
        Delete this chat?
      </h2>
      <p className="mt-2 wrap-anywhere">“{chat.title}” and all of its answers will be gone for good.</p>

      <p role="alert" className="mt-4 text-danger empty:hidden">
        {problem}
      </p>
      {isDeleting && <ServerNotice />}

      <div className="mt-8 flex flex-wrap items-center gap-3">
        <button type="button" className="button-danger" disabled={isDeleting} onClick={handleDelete}>
          {isDeleting ? "Deleting…" : "Delete"}
        </button>
        <button type="button" className="button-quiet" autoFocus onClick={() => dialogRef.current?.close()}>
          Cancel
        </button>
      </div>
    </dialog>
  );
}
