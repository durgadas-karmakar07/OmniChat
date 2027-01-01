import { useEffect, useState } from "react";

import { addFiles } from "@/lib/attachments";

/** Add files that are dropped anywhere on the page, and pictures that are pasted. */
export function useDroppedFiles(): { isDragging: boolean } {
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    const hasFiles = (event: DragEvent) => event.dataTransfer?.types.includes("Files");

    function handleDragOver(event: DragEvent) {
      if (!hasFiles(event)) return;
      // Without this, the browser would leave OmniChat and open the file.
      event.preventDefault();
      setIsDragging(true);
    }

    function handleDragLeave(event: DragEvent) {
      // It is also reported between two parts of the page. Only outside there is no next one.
      if (!event.relatedTarget) setIsDragging(false);
    }

    function handleDrop(event: DragEvent) {
      setIsDragging(false);
      if (!hasFiles(event)) return;
      event.preventDefault();
      addFiles([...event.dataTransfer!.files]);
    }

    function handlePaste(event: ClipboardEvent) {
      const files = [...(event.clipboardData?.files ?? [])];
      // Word and Excel copy a picture of the text along with the text. The text is what people want.
      if (files.length === 0 || event.clipboardData!.types.includes("text/plain")) return;
      // A paste into another field is not meant for the message box.
      if (event.target instanceof Element && event.target.closest("dialog, .question-editor")) return;
      event.preventDefault();
      addFiles(files);
    }

    window.addEventListener("dragover", handleDragOver);
    window.addEventListener("dragleave", handleDragLeave);
    window.addEventListener("drop", handleDrop);
    window.addEventListener("paste", handlePaste);
    return () => {
      window.removeEventListener("dragover", handleDragOver);
      window.removeEventListener("dragleave", handleDragLeave);
      window.removeEventListener("drop", handleDrop);
      window.removeEventListener("paste", handlePaste);
    };
  }, []);

  return { isDragging };
}
