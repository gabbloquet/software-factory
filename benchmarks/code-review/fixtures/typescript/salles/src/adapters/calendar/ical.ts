import { lookup } from "node:dns/promises";
import { BlockList, isIP } from "node:net";
import { UpstreamError } from "../../domain/errors.ts";
import { overlaps, type Slot } from "../../domain/slot.ts";
import type { ExternalCalendar } from "../../ports/calendar.ts";

const PRIVATE = new BlockList();
for (const [network, prefix] of [
  ["0.0.0.0", 8],
  ["10.0.0.0", 8],
  ["100.64.0.0", 10],
  ["127.0.0.0", 8],
  ["169.254.0.0", 16],
  ["172.16.0.0", 12],
  ["192.168.0.0", 16],
] as const) {
  PRIVATE.addSubnet(network, prefix, "ipv4");
}
for (const [network, prefix] of [
  ["::", 128],
  ["::1", 128],
  ["fc00::", 7],
  ["fe80::", 10],
] as const) {
  PRIVATE.addSubnet(network, prefix, "ipv6");
}

export function isPrivateAddress(address: string): boolean {
  const mapped = /^::ffff:(\d+\.\d+\.\d+\.\d+)$/i.exec(address)?.[1];
  if (mapped !== undefined) {
    return PRIVATE.check(mapped, "ipv4");
  }
  const family = isIP(address);
  return family === 0 || PRIVATE.check(address, family === 4 ? "ipv4" : "ipv6");
}

export type IcalOptions = {
  readonly allowedHosts: readonly string[];
  readonly timeoutMs?: number;
  readonly fetch?: typeof fetch;
  readonly resolve?: (host: string) => Promise<string[]>;
};

const MAX_BYTES = 1_000_000;

export class IcalCalendar implements ExternalCalendar {
  readonly #allowed: ReadonlySet<string>;
  readonly #timeoutMs: number;
  readonly #fetch: typeof fetch;
  readonly #resolve: (host: string) => Promise<string[]>;

  constructor(options: IcalOptions) {
    this.#allowed = new Set(options.allowedHosts.map((host) => host.toLowerCase()));
    this.#timeoutMs = options.timeoutMs ?? 10_000;
    this.#fetch = options.fetch ?? fetch;
    this.#resolve =
      options.resolve ??
      (async (host) => (await lookup(host, { all: true })).map((entry) => entry.address));
  }

  async busySlots(calendarUrl: string, range: Slot): Promise<Slot[]> {
    const url = URL.canParse(calendarUrl) ? new URL(calendarUrl) : null;
    if (url === null || url.protocol !== "https:" || !this.#allowed.has(url.hostname)) {
      throw new UpstreamError("calendar", "this calendar address is not allowed");
    }
    const addresses = await this.#resolve(url.hostname);
    if (addresses.length === 0 || addresses.some(isPrivateAddress)) {
      throw new UpstreamError("calendar", "this calendar address is not allowed");
    }
    let response: Response;
    try {
      response = await this.#fetch(url, {
        redirect: "error",
        signal: AbortSignal.timeout(this.#timeoutMs),
      });
    } catch {
      throw new UpstreamError("calendar", "unreachable");
    }
    if (!response.ok) {
      throw new UpstreamError("calendar", `status ${response.status}`);
    }
    const text = await response.text();
    if (text.length > MAX_BYTES) {
      throw new UpstreamError("calendar", "too large");
    }
    return parseEvents(text).filter((event) => overlaps(event, range));
  }
}

const UTC_STAMP = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$/;

function toDate(value: string): Date | null {
  const m = UTC_STAMP.exec(value);
  if (!m) {
    return null;
  }
  const [, y, mo, d, h, mi, s] = m.map(Number);
  return new Date(Date.UTC(y ?? 0, (mo ?? 1) - 1, d, h, mi, s));
}

/** Events with UTC start and end times; others are skipped. */
export function parseEvents(ical: string): Slot[] {
  const lines = ical.replace(/\r?\n[ \t]/g, "").split(/\r?\n/);
  const events: Slot[] = [];
  let start: Date | null = null;
  let end: Date | null = null;
  for (const line of lines) {
    if (line === "BEGIN:VEVENT") {
      start = end = null;
    } else if (line.startsWith("DTSTART")) {
      start = toDate(line.slice(line.indexOf(":") + 1));
    } else if (line.startsWith("DTEND")) {
      end = toDate(line.slice(line.indexOf(":") + 1));
    } else if (line === "END:VEVENT" && start !== null && end !== null && start < end) {
      events.push({ start, end });
    }
  }
  return events;
}
