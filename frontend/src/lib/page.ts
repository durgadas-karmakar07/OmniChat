/** Gets what people read on a web page out of its HTML. */

import { isHardToRead, removeTags } from "@/lib/html";
import { decode } from "@/lib/text";

const NOISE = [
  "script, style, noscript, template, svg, canvas, iframe, object, button, select, textarea, dialog",
  "nav, footer, aside, [hidden], [aria-hidden=true]",
  "[role=navigation], [role=banner], [role=contentinfo], [role=search], [role=complementary], [role=dialog]",
].join(", ");

const BLOCKS = new Set(
  (
    "address article blockquote body br caption dd details div dl dt figcaption figure h1 h2 h3 h4 h5 h6 " +
    "header hr li main ol p pre section summary table tbody tfoot thead tr ul"
  ).split(" "),
);

/** With less text than this, the marked main part is probably not the whole article. */
const ENOUGH_LETTERS = 200;

export type WebPage = { title: string; text: string };

/** Find the title and the readable text of a page, without its menus and footers. */
export function readPage(bytes: Uint8Array, charset?: string): WebPage {
  const html = decode(bytes, charset ?? findCharset(bytes));
  if (isHardToRead(html)) return removeTags(html);
  // A document that is made this way runs no scripts and loads no pictures.
  const page = new DOMParser().parseFromString(html, "text/html");
  const title = (page.title || page.querySelector("h1")?.textContent || "").replace(/\s+/g, " ").trim();

  page.querySelectorAll(NOISE).forEach((element) => element.remove());
  // The header of an article has its title and date. The one of the page has the menu.
  page.querySelectorAll("header").forEach((header) => {
    if (!header.closest("main, article, [role=main]")) header.remove();
  });

  const articles = page.querySelectorAll("article");
  const main = page.querySelector("main, [role=main]") ?? (articles.length === 1 ? articles[0] : null);
  const mainText = main ? toText(main) : "";
  const text = mainText.trim().length >= ENOUGH_LETTERS ? mainText : toText(page.body);
  return { title, text: text.trim().length >= ENOUGH_LETTERS ? text : `${getDescription(page)}\n\n${text}` };
}

/** What a page says about itself for search engines. Videos and some apps have no other text. */
function getDescription(page: Document): string {
  const names = ['meta[property="og:description"]', 'meta[name="description"]'];
  return names.map((name) => page.querySelector(name)?.getAttribute("content") ?? "").find(Boolean) ?? "";
}

/** Pages can name their encoding in the first lines. */
function findCharset(bytes: Uint8Array): string | undefined {
  const start = new TextDecoder("latin1").decode(bytes.subarray(0, 2048));
  return start.match(/<meta[^>]+charset\s*=\s*["']?([\w-]+)/i)?.[1];
}

function toText(root: Element): string {
  const pieces: string[] = [];
  /** How many line breaks there are at the end of the text so far. */
  let breaks = 2;

  function add(text: string) {
    pieces.push(text);
    breaks = 0;
  }

  /** Begin a new line, unless this is the start of one already. */
  function breakLine(wanted: number) {
    if (breaks < wanted) pieces.push("\n".repeat(wanted - breaks));
    breaks = Math.max(breaks, wanted);
  }

  function visit(node: Node, isPre: boolean) {
    if (node.nodeType === Node.TEXT_NODE) {
      const text = node.nodeValue ?? "";
      const words = isPre ? text : text.replace(/\s+/g, " ");
      const visible = breaks > 0 && !isPre ? words.trimStart() : words;
      if (visible) add(visible);
    }
    if (!(node instanceof Element)) return;

    const name = node.localName;
    const isHeading = /^h[1-6]$/.test(name);
    // Headings, paragraphs and lists have an empty line around them, other blocks a line of their own.
    const lines = isHeading || /^(p|ul|ol|pre|table)$/.test(name) ? 2 : BLOCKS.has(name) ? 1 : 0;
    breakLine(lines);
    if (isHeading) add(`${"#".repeat(Number(name[1]))} `);
    if (name === "li") add("- ");
    node.childNodes.forEach((child) => visit(child, isPre || name === "pre"));
    if (name === "td" || name === "th") add("\t");
    breakLine(lines);
  }

  visit(root, false);
  return pieces.join("");
}
