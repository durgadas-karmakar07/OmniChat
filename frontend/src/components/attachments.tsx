"use client";

import { useEffect, useRef, useState } from "react";

import { Icon } from "@/components/icons";
import type { Attachment } from "@/lib/attachments";
import { loadPhoto } from "@/lib/photos";

/** The photos, files and links of a question that was sent. */
export function Attachments({ attachments }: { attachments: Attachment[] }) {
  const photos = attachments.filter(({ kind }) => kind === "photo");
  return (
    // Many photos are smaller, so that the question and its answer still fit on the screen.
    <ul aria-label="Added to this question" className="attachments" data-has-many-photos={photos.length > 3 || undefined}>
      {attachments.map((attachment) => (
        <li key={attachment.id}>
          {attachment.kind === "photo" ? <Photo photo={attachment} /> : <FileOrLink attachment={attachment} />}
        </li>
      ))}
    </ul>
  );
}

function FileOrLink({ attachment }: { attachment: Attachment }) {
  const { kind, name, address, is_cut } = attachment;
  const content = (
    <>
      <Icon name={kind} />
      <span className="min-w-0 pr-3">
        <span className="block truncate">{name}</span>
        {is_cut && <span className="block text-sm text-muted">First part only</span>}
      </span>
    </>
  );
  return address ? (
    <a href={address} target="_blank" rel="noopener noreferrer" className="attachment" title={address}>
      {content}
    </a>
  ) : (
    <div className="attachment" title={name}>
      {content}
    </div>
  );
}

function Photo({ photo }: { photo: Attachment }) {
  const buttonRef = useRef<HTMLButtonElement>(null);
  /** The photo as a data address, or null if it could not be loaded. */
  const [picture, setPicture] = useState<string | null>();
  const [isLarge, setIsLarge] = useState(false);

  // A long chat can have many photos. Each one is loaded when it gets near the screen.
  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (!entry.isIntersecting) return;
        observer.disconnect();
        loadPhoto(photo.id).then(setPicture, () => setPicture(null));
      },
      { rootMargin: "400px" },
    );
    observer.observe(buttonRef.current!);
    return () => observer.disconnect();
  }, [photo.id]);

  function handleClick() {
    if (picture) setIsLarge(true);
    else if (picture === null) {
      setPicture(undefined);
      loadPhoto(photo.id).then(setPicture, () => setPicture(null));
    }
  }

  return (
    <>
      <button ref={buttonRef} type="button" className="photo" onClick={handleClick}>
        {picture ? (
          // eslint-disable-next-line @next/next/no-img-element -- It needs the sign-in, so its address is made here.
          <img src={picture} alt={photo.name} />
        ) : picture === null ? (
          <span className="photo-problem">Couldn&apos;t load this photo. Try again</span>
        ) : (
          <span className="sr-only">Loading {photo.name}</span>
        )}
      </button>
      {isLarge && picture && <LargePhoto name={photo.name} picture={picture} onClose={() => setIsLarge(false)} />}
    </>
  );
}

type LargePhotoProps = { name: string; picture: string; onClose: () => void };

function LargePhoto({ name, picture, onClose }: LargePhotoProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    dialogRef.current?.showModal();
  }, []);

  return (
    // A click anywhere closes it. With the keyboard, Escape and the button do.
    <dialog ref={dialogRef} onClose={onClose} onClick={() => dialogRef.current?.close()} aria-label={name} className="large-photo">
      {/* eslint-disable-next-line @next/next/no-img-element -- It needs the sign-in, so its address is made here. */}
      <img src={picture} alt={name} />
      <button type="button" className="button-icon" aria-label="Close" autoFocus>
        <Icon name="close" />
      </button>
    </dialog>
  );
}
