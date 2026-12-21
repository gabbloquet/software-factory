import { InvalidRequestError } from "./errors.ts";

export const TIME_ZONE = "Europe/Paris";

/** An interval [start, end). */
export type Slot = { readonly start: Date; readonly end: Date };

export function slot(start: Date, end: Date): Slot {
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) {
    throw new InvalidRequestError("a slot needs valid dates");
  }
  if (start >= end) {
    throw new InvalidRequestError("a slot must end after it starts");
  }
  return { start, end };
}

export function overlaps(a: Slot, b: Slot): boolean {
  return a.start < b.end && b.start < a.end;
}

export function durationMinutes(s: Slot): number {
  return (s.end.getTime() - s.start.getTime()) / 60_000;
}

const parts = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  hourCycle: "h23",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
});

/** The local day (YYYY-MM-DD) and minutes since local midnight of an instant, in Paris. */
export function localTime(date: Date): { day: string; minutes: number } {
  const get = (type: string) =>
    parts.formatToParts(date).find((part) => part.type === type)?.value ?? "00";
  return {
    day: `${get("year")}-${get("month")}-${get("day")}`,
    minutes: Number(get("hour")) * 60 + Number(get("minute")),
  };
}

/** The instant at which Paris clocks show `minutes` after midnight on `day` (YYYY-MM-DD). */
export function parisTime(day: string, minutes: number): Date {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) {
    throw new InvalidRequestError(`not a day: ${day}`);
  }
  const [, year, month, date] = match;
  const asUtc = Date.UTC(Number(year), Number(month) - 1, Number(date), 0, minutes);
  const shown = localTime(new Date(asUtc));
  const shownUtc = Date.UTC(
    Number(shown.day.slice(0, 4)),
    Number(shown.day.slice(5, 7)) - 1,
    Number(shown.day.slice(8, 10)),
    0,
    shown.minutes,
  );
  return new Date(asUtc - (shownUtc - asUtc));
}
