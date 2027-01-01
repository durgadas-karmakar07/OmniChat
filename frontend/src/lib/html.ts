/** Goes through the HTML of any page in linear time, to protect the page from what is in it. */

const words = (text: string) => new Set(text.split(" "));

const FORMATS = words("a b big code em font i nobr s small strike strong tt u");
const TABLE_PARTS = words("caption col colgroup tbody td tfoot th thead tr");
/** An end tag only closes what was opened inside of the nearest one of these. */
const WALLS = words(
  "applet marquee object table template annotation-xml desc foreignobject mi mn mo ms mtext title",
);
const BLOCKS = words(
  "address article aside blockquote button center dd details dialog dir div dl dt fieldset figcaption figure " +
    "footer form h1 h2 h3 h4 h5 h6 header hgroup li listing main menu nav ol p pre search section select summary ul",
);
const SPECIAL = new Set([...BLOCKS, ...WALLS]);
/** These have no end tag, or none that matters. */
const SINGLE = words(
  "area base basefont bgsound body br embed frame frameset head hr html image img input keygen link meta " +
    "param source track wbr",
);
/** What is inside of these is no HTML. */
const RAW = words("iframe noembed noframes script style textarea title xmp");
/** In the middle of a drawing or a formula, these end it. */
const NEVER_FOREIGN = words(
  "b big blockquote body br center code dd div dl dt em embed font h1 h2 h3 h4 h5 h6 head hr i img li listing menu " +
    "meta nobr ol p pre ruby s small span strike strong sub sup table tt u ul var",
);
/** Parts of drawings and formulas with ordinary HTML in them. */
const HTML_INSIDE = words("desc foreignobject mi mn mo ms mtext title");

type Tag = {
  name: string;
  isEnd: boolean;
  /** True for <path/>. Only drawings and formulas have such tags, HTML ignores the slash. */
  isEmpty: boolean;
  /** All of it, in small letters. */
  whole: string;
};

type Visitor = {
  /** Returns false to stop. */
  onTag: (tag: Tag) => boolean | void;
  /** Gets the text between two tags, and with a name what is inside of a title, script or the like. */
  onText?: (text: string, name?: string) => void;
  /** Whether the next tag is part of a drawing or a formula. */
  isForeign?: () => boolean;
};

/** One attribute of a tag, or the space before one. */
const ATTRIBUTE = /[\s/]+|[^\s/>][^\s/>=]*(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"'][^\s>]*)?)?/y;

/** Report the tags of a page like a browser sees them, which is not always what a page meant. */
function scanHtml(html: string, { onTag, onText, isForeign = () => false }: Visitor) {
  const opening = /<(?:(\/?)([a-z][^\s/>]*)|[!?/])/gi;
  const commentEnd = /--!?>/g;
  let at = 0;

  while (true) {
    opening.lastIndex = at;
    const match = opening.exec(html);
    onText?.(html.slice(at, match?.index));
    if (!match) return;

    const start = match.index;
    if (match[2] === undefined) {
      // A comment or the like.
      if (html.startsWith("<!--", start)) {
        commentEnd.lastIndex = start + 2;
        at = commentEnd.test(html) ? commentEnd.lastIndex : 0;
      } else {
        const end = isForeign() && html.startsWith("<![CDATA[", start) ? "]]>" : ">";
        at = html.indexOf(end, start) + end.length;
        if (at < start) at = 0;
      }
      if (at === 0) return;
      continue;
    }

    at = opening.lastIndex;
    let isEmpty = false;
    while (html[at] !== ">") {
      ATTRIBUTE.lastIndex = at;
      if (!ATTRIBUTE.test(html)) return;
      isEmpty = html[ATTRIBUTE.lastIndex - 1] === "/" && /[\s/]/.test(html[at]);
      at = ATTRIBUTE.lastIndex;
    }
    at++;

    const name = match[2].toLowerCase();
    const isEnd = match[1] === "/";
    const isRaw = !isEnd && RAW.has(name) && !isForeign();
    if (onTag({ name, isEnd, isEmpty, whole: html.slice(start, at).toLowerCase() }) === false) return;
    if (isRaw) {
      const end = new RegExp(`</${name}(?=[\\s/>])`, "gi");
      end.lastIndex = at;
      const stop = end.exec(html)?.index ?? html.length;
      onText?.(html.slice(at, stop), name);
      at = stop;
    }
  }
}

type Open = {
  name: string;
  isForeign: boolean;
  /** Formats like <b> that have no end tag yet. Every new paragraph begins with all of them again. */
  formats: string[];
  /** How many of these formats are open in this place. */
  openFormats: number;
  /** True for a table with an open cell. Only there, another table can begin inside of it. */
  hasCell?: boolean;
  /** Inside of an <option>: how many tags there were before it. */
  tagsBefore?: number;
};

/**
 * So many steps take a browser up to about a second. An ordinary page needs a small part of them.
 * All of these numbers were measured with Edge.
 */
const MOST_STEPS = 80_000_000;
/** To search for a certain tag is so much slower than just to add one. */
const STEPS_PER_LOOK = 35;
/** The same for comparing two formats, and for opening one again. */
const STEPS_PER_FORMAT = 100;
/** Some tags are only allowed in certain places, so a browser searches for these first. */
const PICKY = words("button hr input optgroup option rp rt");

/**
 * Whether a browser would need very long for this page, because too much of it is open at once.
 *
 * For every tag, a browser can look at all others that are still open. Some hostile or badly
 * broken pages open thousands, and the tab stands still for minutes, or runs out of memory.
 * This follows the rules by which browsers close tags, as far as they matter here. When in
 * doubt, a tag stays open.
 */
export function isHardToRead(html: string): boolean {
  const open: Open[] = [{ name: "", isForeign: false, formats: [], openFormats: 0 }];
  const top = () => open[open.length - 1];
  const isForeign = () => top().isForeign && !HTML_INSIDE.has(top().name);
  let steps = 0;
  let tags = 0;

  /** Find the last open tag with this name, unless there is a wall before it. */
  function find(name: string, walls: Set<string>): number {
    for (let index = open.length - 1; index > 0; index--) {
      // Browsers count the paragraphs, so they don't need to search for these.
      if (name !== "p") steps += STEPS_PER_LOOK;
      if (open[index].name === name) return index;
      if (walls.has(open[index].name)) return -1;
    }
    return -1;
  }

  function close(name: string, walls: Set<string>): boolean {
    const index = find(name, walls);
    if (index > 0) open.length = index;
    return index > 0;
  }

  /** Formats and forms can end before what was opened in them. */
  function takeOut(name: string) {
    const index = find(name, WALLS);
    const { formats } = top();
    if (index > 0) {
      // What was opened in a format has to move out of it.
      if (index < open.length - 1) steps += open.length * STEPS_PER_LOOK;
      open.splice(index, 1);
      if (name !== "form") open.slice(index).forEach((tag) => tag.formats === formats && tag.openFormats--);
    }
    const last = formats.findLastIndex((whole) => toName(whole) === name);
    if (last >= 0) formats.splice(last, 1);
  }

  function push(name: string, change: Partial<Open> = {}) {
    open.push({ ...top(), isForeign: false, hasCell: false, ...change, name });
  }

  /** Before a text, a browser opens all formats again that were closed together with a block. */
  function reopenFormats() {
    const { formats, openFormats } = top();
    for (let count = openFormats; count < formats.length && steps < MOST_STEPS; count++) {
      push(toName(formats[count]), { openFormats: count + 1 });
      steps += open.length * STEPS_PER_LOOK + STEPS_PER_FORMAT;
    }
  }

  function start({ name, isEmpty, whole }: Tag) {
    if (isForeign()) {
      if (!NEVER_FOREIGN.has(name) || (name === "font" && !/\s(color|face|size)\b/.test(whole))) {
        if (!isEmpty) push(name, { isForeign: true });
        return;
      }
      while (isForeign()) open.pop();
    }
    if (!BLOCKS.has(name) && !TABLE_PARTS.has(name)) reopenFormats();
    if (PICKY.has(name)) find("select", NO_WALLS);
    if (TABLE_PARTS.has(name) || name === "table") steps += open.length * 10;
    if (SINGLE.has(name) || RAW.has(name)) return;

    if (TABLE_PARTS.has(name)) {
      const table = Math.max(find("table", TEMPLATE_WALL), find("template", TABLE_WALL));
      if (table < 0) return push(name);
      open.length = table + 1;
      // Formats in a cell end with it.
      const hasCell = /^(td|th|caption)$/.test(name);
      const { formats, openFormats } = hasCell ? NO_FORMATS() : open[table - 1];
      Object.assign(open[table], { formats, openFormats, hasCell });
    } else if (name === "table") {
      const table = find(name, TEMPLATE_WALL);
      if (table > 0 && !open[table].hasCell) open.length = table;
      push(name);
    } else if (name === "svg" || name === "math") {
      if (!isEmpty) push(name, { isForeign: true });
    } else if (/^(applet|marquee|object|template)$/.test(name)) {
      push(name, NO_FORMATS());
    } else if (FORMATS.has(name)) {
      if (name === "a" || name === "nobr") takeOut(name);
      const { formats, openFormats } = top();
      steps += formats.length * STEPS_PER_FORMAT;
      // Browsers remember the same one only three times.
      const same = formats.filter((other) => other === whole);
      const isNew = same.length < 3;
      if (!isNew) formats.splice(formats.indexOf(whole), 1);
      formats.push(whole);
      push(name, { openFormats: isNew ? openFormats + 1 : openFormats });
    } else {
      if (name === "option") {
        if (top().name === name) open.pop();
        return push(name, { tagsBefore: top().tagsBefore ?? tags });
      }
      if (name === "li") close(name, LIST_WALLS);
      if ((name === "dd" || name === "dt") && !close("dd", LIST_WALLS)) close("dt", LIST_WALLS);
      // Every other block ends a paragraph, like the next paragraph does.
      if (BLOCKS.has(name) && name !== "button" && name !== "select") close("p", BUTTON_WALLS);
      push(name);
    }
  }

  function end(name: string) {
    for (let index = open.length - 1; open[index].isForeign; index--) {
      if (open[index].name !== name) continue;
      open.length = index;
      return;
    }
    if (isForeign() && (name === "p" || name === "br")) while (isForeign()) open.pop();

    // What is in a cell ends with the next cell or the table.
    if (TABLE_PARTS.has(name)) return;
    if (name === "table") close(name, TEMPLATE_WALL);
    else if (name === "template") close(name, NO_WALLS);
    else if (FORMATS.has(name) || name === "form") takeOut(name);
    else if (name === "p") close(name, BUTTON_WALLS);
    else close(name, BLOCKS.has(name) || /^(applet|marquee|object)$/.test(name) ? WALLS : SPECIAL);
  }

  scanHtml(html, {
    isForeign,
    onTag(tag) {
      if (tag.isEnd) end(tag.name);
      else start(tag);
      tags++;
      // An option looks at everything that is in it whenever something is added.
      steps += open.length + 2 * (tags - (top().tagsBefore ?? tags));
      return steps < MOST_STEPS;
    },
    onText(text, name) {
      if (text && !name) reopenFormats();
    },
  });
  return steps >= MOST_STEPS;
}

const NO_WALLS = new Set<string>();
const NO_FORMATS = () => ({ formats: [], openFormats: 0 });
const TEMPLATE_WALL = words("template");
const TABLE_WALL = words("table");
const BUTTON_WALLS = new Set([...WALLS, "button"]);
/** A paragraph, an address and a <div> are the only blocks that end with the item of a list. */
const LIST_WALLS = new Set([...SPECIAL].filter((name) => !/^(address|div|p)$/.test(name)));

const toName = (whole: string) => whole.match(/^<([^\s/>]+)/)![1];

/** Take the tags out of a page that is too hard to read in the usual way. */
export function removeTags(html: string): { title: string; text: string } {
  const pieces: string[] = [];
  let title = "";
  scanHtml(html, {
    onTag({ name }) {
      if (name === "td" || name === "th") pieces.push("\t");
      else if (BLOCKS.has(name) || name === "br" || name === "tr") pieces.push("\n");
    },
    onText(text, name) {
      if (name === "title") title ||= text;
      else if (!name) pieces.push(text.replace(/\s+/g, " "));
    },
  });
  return { title: toPlain(title), text: toPlain(pieces.join("")) };
}

/** Write signs like &amp; as what they stand for. Without any tags, this is quick for every text. */
function toPlain(text: string): string {
  return new DOMParser().parseFromString(text.replaceAll("<", "&lt;"), "text/html").body.textContent ?? "";
}
