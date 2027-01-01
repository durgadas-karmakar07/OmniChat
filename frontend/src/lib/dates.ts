/** Days and times, as they are where the user is. */

/** A day without a time, such as "2026-12-31". Days in this form can be compared and sorted. */
export type Day = string;

/** The name of the user's time zone, such as "Asia/Kolkata". */
export function getTimeZone(): string {
  // Many browsers still use the old name of this city, which newer lists of time zones leave out.
  return new Intl.DateTimeFormat().resolvedOptions().timeZone.replace("Asia/Calcutta", "Asia/Kolkata");
}

export function toDay(date: Date): Day {
  const parts = [date.getFullYear(), date.getMonth() + 1, date.getDate()];
  return parts.map((part) => String(part).padStart(2, "0")).join("-");
}

/** The last days until today, for example 7 of them. Returns the first and the last one. */
export function getLastDays(count: number): [Day, Day] {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth(), now.getDate() - count + 1);
  return [toDay(first), toDay(now)];
}

/** A month: this one is 0 and the last one is -1. It ends today if it isn't over yet. */
export function getMonth(offset: 0 | -1): [Day, Day] {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() + offset, 1);
  // Day 0 is the day before the first one, so this is the last day of the month before.
  const last = offset === 0 ? now : new Date(now.getFullYear(), now.getMonth(), 0);
  return [toDay(first), toDay(last)];
}

/** Every day from the first to the last one. */
export function listDays(first: Day, last: Day): Day[] {
  const days: Day[] = [];
  const date = toDate(first);
  while (toDay(date) <= last) {
    days.push(toDay(date));
    date.setDate(date.getDate() + 1);
  }
  return days;
}

// Noon exists everywhere. In some countries, the clocks skip midnight when summer time begins.
const toDate = (day: Day) => new Date(`${day}T12:00`);

export function formatDay(day: Day, options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short" }): string {
  return toDate(day).toLocaleDateString(undefined, options);
}

/** Write a short text so that no line ends in the middle of it, such as "11:43 PM". */
function keepTogether(text: string): string {
  return text.replaceAll(" ", "\u00a0");
}

/** Say when something happens, such as "at 11:43 PM", or with the day if that is another one. */
export function formatMoment(time: number, now: number): string {
  const date = new Date(time);
  const clock = keepTogether(date.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" }));
  const isSameDay = toDay(date) === toDay(new Date(now));
  return isSameDay ? `at ${clock}` : `on ${keepTogether(formatDay(toDay(date)))} at ${clock}`;
}

/** Say how long ago something was, such as "43 min ago". */
export function formatAge(milliseconds: number): string {
  return milliseconds < 60_000 ? "just now" : `${formatDuration(milliseconds)} ago`;
}

/** Say how long something takes, such as "43 min". */
export function formatDuration(milliseconds: number): string {
  const minutes = Math.floor(milliseconds / 60_000);
  if (minutes < 1) return "less than a minute";
  if (minutes < 60) return keepTogether(`${minutes} min`);
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return keepTogether(minutes % 60 ? `${hours} h ${minutes % 60} min` : `${hours} h`);
  const days = Math.floor(hours / 24);
  return keepTogether(days === 1 ? "1 day" : `${days} days`);
}
