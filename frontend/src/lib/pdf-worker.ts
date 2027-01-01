/** The worker that reads a PDF, with the library pdf.js from Mozilla. Only pdf.ts starts it. */

// The "legacy" files bring along most of what browsers that are a few years old don't have yet.
import { getDocument, InvalidPDFException, PasswordException, VerbosityLevel } from "pdfjs-dist/legacy/build/pdf.mjs";
// The second half of the library. The first half finds it here instead of starting another worker.
import "pdfjs-dist/legacy/build/pdf.worker.min.mjs";
import type { PDFPageProxy, TextItem } from "pdfjs-dist/types/src/display/api";
import { MAX_LETTERS, tidy } from "@/lib/text";

export type PdfAnswer =
  /** One more page is done. It shows that the worker is still busy. */
  | { kind: "page" }
  | { kind: "text"; text: string }
  /** The code of an ApiError. */
  | { kind: "problem"; code: string };

/** A piece of text that the PDF writes in one go: often a word or a line, sometimes one letter. */
type Piece = {
  text: string;
  start: number;
  end: number;
  height: number;
  size: number;
  /** Arabic and Hebrew are written from right to left. */
  isFromRight: boolean;
  /** True if the PDF has a space before it. */
  hasSpace: boolean;
};

// Browsers have this since 2023 or 2024, and the library needs it without bringing it along.
Promise.withResolvers ??= function withResolvers<Value>() {
  let resolve!: PromiseWithResolvers<Value>["resolve"];
  let reject!: PromiseWithResolvers<Value>["reject"];
  const promise = new Promise<Value>((...both) => ([resolve, reject] = both));
  return { promise, resolve, reject };
};

const answer = (message: PdfAnswer) => self.postMessage(message);

self.addEventListener("message", async ({ data }: MessageEvent<unknown>) => {
  if (!(data instanceof ArrayBuffer)) return;
  try {
    answer(await readPages(data));
  } catch (error) {
    answer({ kind: "problem", code: findCode(error) });
  }
});

function findCode(error: unknown): string {
  if (error instanceof PasswordException) return "file_locked";
  if (error instanceof InvalidPDFException) return "file_broken";
  return "pdf_reader_failed";
}

async function readPages(data: ArrayBuffer): Promise<PdfAnswer> {
  const file = await getDocument({ data, verbosity: VerbosityLevel.ERRORS }).promise;
  const pages: string[] = [];
  let letters = 0;
  let isDamaged = false;

  for (let number = 1; number <= file.numPages && letters <= MAX_LETTERS; number++) {
    try {
      const text = await readPage(await file.getPage(number));
      if (text) pages.push(`[Page ${number}]\n${text}`);
      letters += text.length;
    } catch {
      // The other pages are still worth reading, but nobody should think that this one is empty.
      pages.push(`[Page ${number}]\n(This page is damaged and could not be read.)`);
      isDamaged = true;
    }
    answer({ kind: "page" });
  }

  if (!letters) return { kind: "problem", code: isDamaged ? "file_broken" : "pdf_without_text" };
  return { kind: "text", text: pages.join("\n\n") };
}

async function readPage(page: PDFPageProxy): Promise<string> {
  const pieces: Piece[] = [];
  const reader = page.streamTextContent().getReader();
  let letters = 0;
  let hasSpace = false;
  while (letters <= MAX_LETTERS) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const item of value.items as TextItem[]) {
      if (item.str.trim()) {
        pieces.push(toPiece(item, hasSpace));
        letters += item.str.length;
        hasSpace = false;
      } else {
        hasSpace ||= item.str !== "";
      }
    }
  }
  return tidy(orderVowels(joinLines(toLines(pieces)))).text;
}

/** Turn the position, so that text which is written upwards or downwards has lines as well. */
function toPiece({ str, dir, transform, width, height }: TextItem, hasSpace: boolean): Piece {
  const [a, b, , , x, y] = transform;
  const size = Math.hypot(a, b) || 1;
  const start = (x * a + y * b) / size;
  return {
    // Some PDFs name the shape of a letter instead of the letter itself. Models know the letter.
    text: str.replace(/[\u2e80-\u2fdf\ufb1d-\ufdff\ufe70-\ufefc]+/g, (shapes) => shapes.normalize("NFKC")),
    start,
    end: start + width,
    height: (y * a - x * b) / size,
    size: height || size,
    isFromRight: dir === "rtl",
    hasSpace,
  };
}

/** Pieces that stand next to each other belong to the same line. */
function toLines(pieces: Piece[]): Piece[][] {
  const lines: Piece[][] = [];
  for (const piece of pieces) {
    const last = lines.at(-1)?.at(-1);
    // Small raised numbers are a little higher than the rest of their line.
    const isSameLine = last && Math.abs(last.height - piece.height) < Math.max(last.size, piece.size) / 2;
    if (isSameLine) lines.at(-1)!.push(piece);
    else lines.push([piece]);
  }
  return lines;
}

/** A paragraph begins where the distance to the line above is larger than usual on this page. */
function joinLines(lines: Piece[][]): string {
  const distances = lines.map((line, index) => (index ? lines[index - 1][0].height - line[0].height : 0));
  const downwards = distances.filter((distance) => distance > 0).sort((one, other) => one - other);
  const usual = downwards[Math.floor(downwards.length / 2)] ?? 0;

  return lines
    .map((line, index) => {
      // Going up means that the next column begins.
      const isParagraph = distances[index] < 0 || distances[index] > usual * 1.3;
      return (isParagraph ? "\n" : "") + joinPieces(line);
    })
    .join("\n");
}

function joinPieces(line: Piece[]): string {
  const pieces = line.some(({ isFromRight }) => isFromRight) ? orderFromRight(line) : line;
  return pieces
    .map((piece, index) => {
      if (!index) return piece.text;
      const last = pieces[index - 1];
      const gap = Math.max(piece.start - last.end, last.start - piece.end) / Math.max(piece.size, last.size);
      // Spaces between words are narrower than this, so these are the columns of a table.
      if (gap > 0.6) return "\t" + piece.text;
      return (piece.hasSpace || gap > 0.15 ? " " : "") + piece.text;
    })
    .join("")
    .replace(/ {2,}/g, " ");
}

/** Many PDFs write Arabic and Hebrew letter by letter from left to right. This is how people read it. */
function orderFromRight(line: Piece[]): Piece[] {
  const letters = (pieces: Piece[]) => pieces.reduce((sum, { text }) => sum + text.length, 0);
  const isMostlyFromRight = letters(line.filter(({ isFromRight }) => isFromRight)) > letters(line) / 2;

  // Numbers and foreign words inside such a line still go from left to right.
  const runs: Piece[][] = [];
  for (const piece of line.toSorted((one, other) => one.start - other.start)) {
    const run = runs.at(-1);
    // The order has changed, so only the gaps can say where the spaces are.
    const moved = { ...piece, hasSpace: false };
    if (run?.[0].isFromRight !== piece.isFromRight) runs.push([moved]);
    else if (piece.isFromRight) run.unshift(moved);
    else run.push(moved);
  }
  return (isMostlyFromRight ? runs.reverse() : runs).flat();
}

/**
 * Hindi and other Indian scripts show some vowels before the letter after which they are spoken and
 * stored. Many PDFs store them as shown. No word can begin with such a vowel, so that gives it away.
 */
function orderVowels(text: string): string {
  const vowels = "[\u093f\u09bf\u09c7\u09c8\u0a3f\u0abf\u0b47\u0bc6-\u0bc8\u0d46-\u0d48]";
  if (!new RegExp(`(?<![\\p{L}\\p{M}])${vowels}\\p{Lo}`, "u").test(text)) return text;

  // Several letters can be joined into one, and a dot below belongs to its letter.
  const dot = "[\u093c\u09bc\u0a3c\u0abc\u0b3c]?";
  const joiner = "[\u094d\u09cd\u0a4d\u0acd\u0b4d\u0bcd\u0d4d]";
  const letters = `(?:\\p{Lo}${dot}${joiner})*\\p{Lo}${dot}`;
  return text.replace(new RegExp(`(${vowels})(${letters})`, "gu"), "$2$1").normalize("NFC");
}
