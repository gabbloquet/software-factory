import { describe, expect, it } from "vitest";
import { IcalCalendar, isPrivateAddress, parseEvents } from "../../src/adapters/calendar/ical.ts";
import { slot } from "../../src/domain/slot.ts";

const ICS = [
  "BEGIN:VCALENDAR",
  "BEGIN:VEVENT",
  "SUMMARY:Rehearsal",
  "DTSTART:20270316T190000Z",
  "DTEND:20270316T210000Z",
  "END:VEVENT",
  "BEGIN:VEVENT",
  "DTSTART;TZID=Europe/Paris:20270317T190000",
  "DTEND;TZID=Europe/Paris:20270317T210000",
  "END:VEVENT",
  "END:VCALENDAR",
].join("\r\n");

const day = slot(new Date("2027-03-16T00:00:00Z"), new Date("2027-03-18T00:00:00Z"));

function calendar(addresses: string[] = ["93.184.215.14"]) {
  const fetched: { url: string; init: RequestInit | undefined }[] = [];
  const ical = new IcalCalendar({
    allowedHosts: ["calendar.example.org"],
    resolve: async () => addresses,
    fetch: async (url, init) => {
      fetched.push({ url: String(url), init });
      return new Response(ICS);
    },
  });
  return { ical, fetched };
}

describe("iCal calendar", () => {
  it("reads the busy slots of an allowed https calendar, without following redirects", async () => {
    const { ical, fetched } = calendar();
    const busy = await ical.busySlots("https://calendar.example.org/choir.ics", day);
    expect(busy.map((s) => s.start.toISOString())).toEqual(["2027-03-16T19:00:00.000Z"]);
    expect(fetched[0]?.init?.redirect).toBe("error");
  });

  it.each([
    "http://calendar.example.org/choir.ics",
    "https://evil.example.com/choir.ics",
    "not a url",
  ])("refuses %s", async (url) => {
    const { ical, fetched } = calendar();
    await expect(ical.busySlots(url, day)).rejects.toThrow("not allowed");
    expect(fetched).toHaveLength(0);
  });

  it("refuses an allowed host that resolves to a private address", async () => {
    const { ical, fetched } = calendar(["10.0.0.5"]);
    await expect(ical.busySlots("https://calendar.example.org/choir.ics", day)).rejects.toThrow("not allowed");
    expect(fetched).toHaveLength(0);
  });

  it.each(["127.0.0.1", "169.254.169.254", "192.168.1.1", "::1", "fd00::1", "::ffff:10.0.0.1"])(
    "%s is private",
    (address) => expect(isPrivateAddress(address)).toBe(true),
  );

  it("a public address is not private", () => {
    expect(isPrivateAddress("93.184.215.14")).toBe(false);
  });

  it("skips events without UTC times", () => {
    expect(parseEvents(ICS)).toHaveLength(1);
  });
});
