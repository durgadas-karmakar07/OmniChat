/** Gets the text of PDF files. The reading itself happens in pdf-worker.ts, so that the page doesn't freeze. */

import { ApiError } from "@/lib/api";
import type { PdfAnswer } from "@/lib/pdf-worker";

/** If nothing is heard from the worker for this many milliseconds, it will never answer. */
const PATIENCE = 120_000;

/**
 * Get the text of a PDF. Each page with text begins with a line like "[Page 3]".
 *
 * It stops once there is more text than the app keeps, so the caller sees that a part is missing.
 * The data is handed over to the worker, so the caller can't use it afterwards.
 */
export async function readPdf(data: ArrayBuffer): Promise<string> {
  let worker: Worker | undefined;
  try {
    // The worker and its library are large. They are only loaded when somebody really adds a PDF.
    worker = new Worker(new URL("./pdf-worker.ts", import.meta.url), { type: "module" });
    worker.postMessage(data, [data]);
    const answer = await waitForAnswer(worker);
    if (answer.kind === "problem") throw new ApiError(answer.code);
    return answer.text;
  } catch (error) {
    throw error instanceof ApiError ? error : new ApiError("pdf_reader_failed");
  } finally {
    // Everything that the library holds is in the worker and ends with it.
    worker?.terminate();
  }
}

function waitForAnswer(worker: Worker): Promise<Exclude<PdfAnswer, { kind: "page" }>> {
  return new Promise((resolve, reject) => {
    let timer = setTimeout(reject, PATIENCE);
    const stop = (end: () => void) => {
      clearTimeout(timer);
      end();
    };
    // Its files didn't arrive, this browser is too old for them, or there is not enough memory.
    worker.addEventListener("error", () => stop(reject));
    worker.addEventListener("message", ({ data }: MessageEvent<PdfAnswer>) => {
      if (data.kind === "text" || data.kind === "problem") stop(() => resolve(data));
      else {
        clearTimeout(timer);
        timer = setTimeout(reject, PATIENCE);
      }
    });
  });
}
