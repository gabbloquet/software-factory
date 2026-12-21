import { describe, expect, it } from "vitest";
import { SearchSlots } from "../../src/app/search-slots.ts";
import { BookingPolicy } from "../../src/domain/policy.ts";
import { defaultRules } from "../../src/domain/rules.ts";
import { slot } from "../../src/domain/slot.ts";
import { alice, booking, chess, choir, dara, greatHall, smallRoom } from "../fakes/data.ts";
import {
  FixedClock,
  InMemoryAssociations,
  InMemoryBookings,
  InMemoryRooms,
  StaticCalendar,
} from "../fakes/index.ts";

function search(now: string, calendar = new StaticCalendar()) {
  return new SearchSlots({
    rooms: new InMemoryRooms([greatHall, smallRoom]),
    reader: new InMemoryBookings([booking()]),
    associations: new InMemoryAssociations([chess, choir]),
    calendar,
    clock: new FixedClock(now),
    policy: new BookingPolicy(defaultRules),
  });
}

const starts = (free: { slot: { start: Date } }[]) => free.map((f) => f.slot.start.toISOString());

describe("search free slots", () => {
  it("skips taken slots, the past and rooms that are too small", async () => {
    const free = await search("2027-03-16T15:00:00Z").execute(alice, {
      day: "2027-03-16",
      durationMinutes: 120,
      attendees: 30,
    });
    expect(free.every((f) => f.room.id === greatHall.id)).toBe(true);
    // 16:00 to 18:00, then 20:00 to 22:00 in Paris: the booking holds 18:00 to 20:00.
    expect(starts(free)).toEqual(["2027-03-16T15:00:00.000Z", "2027-03-16T19:00:00.000Z"]);
  });

  it("skips the slots where the association's own calendar is busy", async () => {
    const rehearsal = slot(new Date("2027-03-16T19:00:00Z"), new Date("2027-03-16T21:00:00Z"));
    const free = await search("2027-03-16T15:00:00Z", new StaticCalendar([rehearsal])).execute(dara, {
      day: "2027-03-16",
      durationMinutes: 60,
      attendees: 50,
    });
    expect(starts(free)).toEqual(["2027-03-16T15:00:00.000Z", "2027-03-16T15:30:00.000Z", "2027-03-16T16:00:00.000Z"]);
  });
});
