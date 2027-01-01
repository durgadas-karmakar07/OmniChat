"use client";

import { useRef, useState, type ChangeEvent, type MouseEvent } from "react";

import { Icon } from "@/components/icons";
import { LinkDialog } from "@/components/link-dialog";
import { addFiles } from "@/lib/attachments";

// The menu is a popover, so the browser closes it on Escape and on a click beside it.
const closesMenu = { popoverTarget: "add-menu", popoverTargetAction: "hide" } as const;

/** The round plus button in the message box. It adds photos, files and links to the question. */
export function AddMenu({ onDone }: { onDone: () => void }) {
  const menuRef = useRef<HTMLDivElement>(null);
  const photoInputRef = useRef<HTMLInputElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isAddingLink, setIsAddingLink] = useState(false);

  /** A popover doesn't know where its button is, so this puts it just above. */
  function placeMenu({ currentTarget }: MouseEvent) {
    const { left, top } = currentTarget.getBoundingClientRect();
    menuRef.current!.style.left = `${left}px`;
    menuRef.current!.style.bottom = `${document.documentElement.clientHeight - top + 8}px`;
  }

  function handleFiles({ currentTarget }: ChangeEvent<HTMLInputElement>) {
    addFiles([...(currentTarget.files ?? [])]);
    // Otherwise the browser would not report it when the same file is chosen again.
    currentTarget.value = "";
    onDone();
  }

  return (
    <>
      <button type="button" className="button-icon" aria-label="Add" title="Add" popoverTarget="add-menu" onClick={placeMenu}>
        <Icon name="plus" />
      </button>

      <div ref={menuRef} id="add-menu" popover="auto" aria-label="Add" className="menu">
        <button type="button" className="button-text" onClick={() => photoInputRef.current?.click()} {...closesMenu}>
          <Icon name="photo" />
          Photo
        </button>
        <button type="button" className="button-text" onClick={() => fileInputRef.current?.click()} {...closesMenu}>
          <Icon name="file" />
          File
        </button>
        <button type="button" className="button-text" onClick={() => setIsAddingLink(true)} {...closesMenu}>
          <Icon name="link" />
          Link
        </button>
      </div>

      <input ref={photoInputRef} type="file" accept="image/*" multiple hidden onChange={handleFiles} />
      <input ref={fileInputRef} type="file" multiple hidden onChange={handleFiles} />

      {isAddingLink && (
        <LinkDialog
          onClose={() => {
            setIsAddingLink(false);
            onDone();
          }}
        />
      )}
    </>
  );
}
