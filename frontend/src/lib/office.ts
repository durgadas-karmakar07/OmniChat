/** Gets the text out of Word, Excel and PowerPoint files. */

import { ApiError } from "@/lib/api";
import { MAX_LETTERS, tidy, type ReadText } from "@/lib/text";
import { scanXml, type Limits, type Tag } from "@/lib/xml";
import { openZip, type Zip } from "@/lib/zip";

/** A tiny file can unpack to gigabytes. No honest document needs more than this. */
const MAX_BYTES = 100_000_000;

type Archive = { parts: Zip; limits: Limits };

/** Collects text until there is as much as the server takes. */
class Collector {
  text = "";
  isCut = false;

  add(text: string) {
    this.text += text;
    if (this.text.length > MAX_LETTERS) this.isCut = true;
  }
}

/**
 * Read a file that starts like a zip archive. Other archives than those of Office are refused.
 * It stops as soon as the text isn't wanted any more.
 */
export async function readOffice(file: Blob, isWanted: () => boolean): Promise<ReadText> {
  const archive = { parts: await openZip(file), limits: { bytesLeft: MAX_BYTES, isWanted } };
  const output = new Collector();

  if (archive.parts.has("xl/workbook.xml")) await readExcel(archive, output);
  else if (archive.parts.has("ppt/presentation.xml")) await readPowerPoint(archive, output);
  else if (archive.parts.has("word/document.xml")) await readWord(archive, output);
  else throw new ApiError("file_not_readable");

  return tidy(output.text, output.isCut);
}

/** Go through one part of the archive, unless it is missing or there is enough text already. */
async function scan(
  archive: Archive,
  part: string,
  output: Collector,
  onTag: (tag: Tag) => void,
  onText?: (text: string) => void,
) {
  const open = archive.parts.get(part);
  if (!open || output.isCut) return;
  const isComplete = await scanXml(await open(), { onTag, onText, isDone: () => output.isCut }, archive.limits);
  if (!isComplete) output.isCut = true;
}

async function readWord(archive: Archive, output: Collector) {
  for (const part of ["word/document.xml", "word/footnotes.xml", "word/endnotes.xml"]) {
    await readParagraphs(archive, part, output);
  }
}

async function readPowerPoint(archive: Archive, output: Collector) {
  for (const [index, { part }] of (await listParts(archive, "ppt", "presentation", "sldId")).entries()) {
    output.add(`\nSlide ${index + 1}\n`);
    await readParagraphs(archive, part, output);
  }
}

/** What is inside these is a setting, a copy of something else, or text that was moved away. */
const SKIPPED = new Set(["pPr", "rPr", "Fallback", "moveFrom"]);

async function readParagraphs(archive: Archive, part: string, output: Collector) {
  let skipped = 0;
  let cells = 0;
  let isText = false;
  let isCellEmpty = true;

  function onTag({ name, isEnd, isEmpty }: Tag) {
    const step = isEmpty ? 0 : isEnd ? -1 : 1;
    if (SKIPPED.has(name)) skipped += step;
    else if (skipped > 0) return;
    else if (name === "t") isText = step > 0;
    else if (name === "tc") {
      cells += step;
      isCellEmpty = true;
      if (isEnd) output.add("\t");
    } else if (name === "tab") output.add("\t");
    else if (name === "br" || name === "cr") output.add(cells > 0 ? " " : "\n");
    else if (name === "tr" && isEnd) output.add("\n");
    // A cell can have several paragraphs, but its row stays on one line.
    else if (name === "p" && cells > 0) {
      if (step > 0 && !isCellEmpty) output.add(" ");
    } else if (name === "p" && isEnd) output.add("\n");
  }

  await scan(archive, part, output, onTag, (text) => {
    if (!isText || skipped > 0) return;
    output.add(text);
    isCellEmpty = false;
  });
}

/** List the sheets or slides in the order in which people see them. */
async function listParts(archive: Archive, folder: string, main: string, tagName: string) {
  const output = new Collector();
  const places = new Map<string, string>();
  await scan(archive, `${folder}/_rels/${main}.xml.rels`, output, ({ name, get }) => {
    const target = get("Target");
    if (name !== "Relationship" || !target) return;
    places.set(get("Id") ?? "", target.startsWith("/") ? target.slice(1) : `${folder}/${target}`);
  });

  const parts: { name: string; part: string }[] = [];
  await scan(archive, `${folder}/${main}.xml`, output, ({ name, get }) => {
    const part = name === tagName && places.get(get("r:id") ?? "");
    if (part) parts.push({ name: get("name") ?? "", part });
  });
  return parts;
}

async function readExcel(archive: Archive, output: Collector) {
  const strings = await readSharedStrings(archive, output);
  const { dateStyles, firstDay } = await readDateSettings(archive);

  for (const { name, part } of await listParts(archive, "xl", "workbook", "sheet")) {
    output.add(`\nSheet: ${name}\n`);
    let row = "";
    let column = 0;
    let type: string | undefined;
    let isDate = false;
    let isValue = false;
    let value = "";

    await scan(
      archive,
      part,
      output,
      (tag) => {
        if (tag.name === "row" && tag.isEnd) {
          if (row) output.add(`${row}\n`);
          row = "";
          column = 0;
        } else if (tag.name === "c" && !tag.isEnd) {
          type = tag.get("t");
          isDate = dateStyles.has(Number(tag.get("s") ?? 0));
          value = "";
          // Empty cells are left out of the file, but the columns have to stay in line.
          const place = toColumn(tag.get("r")) ?? column;
          if (!tag.isEmpty) {
            row += "\t".repeat(Math.min(Math.max(place - column, 0), 100));
            column = place;
          }
        } else if (tag.name === "c") {
          row += toCellText(value, type, strings, isDate ? firstDay : undefined).replace(/\s+/g, " ");
          // One row can be longer than everything that is needed.
          if (row.length > MAX_LETTERS) output.add(row);
        } else if (tag.name === "v" || tag.name === "t") {
          isValue = !tag.isEnd && !tag.isEmpty;
        }
      },
      (text) => {
        if (isValue) value += text;
        // One cell can be longer than everything that is needed.
        if (value.length > MAX_LETTERS) output.add(value);
      },
    );
  }
}

/** Excel keeps every text once, in a list, and the cells only say which one it is. */
async function readSharedStrings(archive: Archive, output: Collector): Promise<string[]> {
  const strings: string[] = [];
  let isText = false;
  let letters = 0;
  const open = archive.parts.get("xl/sharedStrings.xml");
  if (!open) return strings;

  const isComplete = await scanXml(
    await open(),
    {
      onTag({ name, isEnd, isEmpty }) {
        if (name === "si" && !isEnd) strings.push("");
        if (name === "t") isText = !isEnd && !isEmpty;
      },
      onText(text) {
        if (!isText) return;
        letters += text.length;
        strings[strings.length - 1] += text;
      },
      isDone: () => letters > 100 * MAX_LETTERS,
    },
    archive.limits,
  );
  if (!isComplete) output.isCut = true;
  return strings;
}

/** Excel saves a date as a number of days. Only the style of its cell tells that it is a date. */
async function readDateSettings(archive: Archive) {
  const output = new Collector();
  const ownFormats = new Map<string, string>();
  const dateStyles = new Set<number>();
  let isInList = false;
  let count = 0;

  await scan(archive, "xl/styles.xml", output, ({ name, isEnd, get }) => {
    if (name === "numFmt") ownFormats.set(get("numFmtId") ?? "", get("formatCode") ?? "");
    else if (name === "cellXfs") isInList = !isEnd;
    else if (name === "xf" && isInList && !isEnd) {
      const id = get("numFmtId") ?? "";
      if (isDateFormat(Number(id), ownFormats.get(id))) dateStyles.add(count);
      count++;
    }
  });

  // The day with the number 0, in days before 1970. Old Excel files from a Mac start in 1904.
  let firstDay = 25_569;
  await scan(archive, "xl/workbook.xml", output, ({ name, get }) => {
    if (name === "workbookPr" && /^(1|true)$/.test(get("date1904") ?? "")) firstDay = 24_107;
  });
  return { dateStyles, firstDay };
}

function isDateFormat(id: number, format?: string): boolean {
  if (format === undefined) return (id >= 14 && id <= 22) || id === 45 || id === 47;
  // A format like [h]:mm is a length of time, which can have more than 24 hours.
  if (/\[[hms]+\]/i.test(format)) return false;
  return /[dmyhs]/i.test(format.replace(/"[^"]*"|\\.|\[[^\]]*\]/g, ""));
}

/** "C7" is in column 2, because the first one has the number 0. */
function toColumn(place?: string): number | undefined {
  const letters = place?.match(/^[A-Z]{1,3}/)?.[0];
  if (!letters) return undefined;
  return [...letters].reduce((column, letter) => column * 26 + letter.charCodeAt(0) - 64, 0) - 1;
}

function toCellText(value: string, type: string | undefined, strings: string[], firstDay?: number): string {
  if (type === "s") return strings[Number(value)] ?? "";
  if (type === "b") return value === "1" ? "TRUE" : "FALSE";
  if (!value || (type && type !== "n") || Number.isNaN(Number(value))) return value;
  // Excel's own rounding: 0.1 + 0.2 is saved as 0.30000000000000004, but shown as 0.3.
  const number = Number(Number(value).toPrecision(15));
  return firstDay === undefined ? String(number) : toDateText(number, firstDay);
}

function toDateText(days: number, firstDay: number): string {
  // After the year 9999, Excel has no dates either.
  if (days < 0 || days >= 2_958_466) return String(days);
  const date = new Date(Math.round((days - firstDay) * 86_400) * 1000).toISOString();
  if (days < 1) return date.slice(11, 16);
  return Number.isInteger(days) ? date.slice(0, 10) : date.slice(0, 16).replace("T", " ");
}
