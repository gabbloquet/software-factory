import { describe, expect, it } from "vitest";
import { canCancel } from "../../src/domain/booking.ts";
import { BookingPolicy } from "../../src/domain/policy.ts";
import { defaultRules } from "../../src/domain/rules.ts";
import { slot } from "../../src/domain/slot.ts";
import { alice, booking, bruno, chloe, dara, greatHall, smallRoom, tuesdayEvening } from "../fakes/data.ts";

const policy = new BookingPolicy(defaultRules);

describe("booking policy", () => {
  it("accepts a free slot within opening hours and capacity", () => {
    expect(policy.violations({ room: greatHall, slot: tuesdayEvening, attendees: 40 }, { existing: [] })).toEqual([]);
  });

  it("refuses a slot outside opening hours", () => {
    const late = slot(new Date("2027-03-16T20:30:00Z"), new Date("2027-03-16T21:30:00Z"));
    expect(policy.violations({ room: greatHall, slot: late, attendees: 10 }, { existing: [] })).toEqual([
      "Great hall is open from 08:00 to 22:00",
    ]);
  });

  it("refuses more people than the room holds", () => {
    expect(policy.violations({ room: smallRoom, slot: tuesdayEvening, attendees: 13 }, { existing: [] })).toEqual([
      "Small room holds at most 12 people",
    ]);
  });

  it("refuses an overlap with an active booking, not with a cancelled one", () => {
    const candidate = { room: greatHall, slot: tuesdayEvening, attendees: 10 };
    expect(policy.violations(candidate, { existing: [booking()] })).toEqual([
      "Great hall is already booked at that time",
    ]);
    expect(policy.violations(candidate, { existing: [booking({ status: "cancelled" })] })).toEqual([]);
  });

  it("refuses a booking longer than four hours", () => {
    const long = slot(new Date("2027-03-16T08:00:00Z"), new Date("2027-03-16T12:30:00Z"));
    expect(policy.violations({ room: greatHall, slot: long, attendees: 10 }, { existing: [] })).toEqual([
      "a booking lasts at most 4 hours",
    ]);
  });
});

describe("who can cancel", () => {
  it("the member who asked, or a manager of the same association", () => {
    expect(canCancel(alice, booking())).toBe(true);
    expect(canCancel(chloe, booking())).toBe(false);
    expect(canCancel(bruno, booking())).toBe(true);
    expect(canCancel(dara, booking())).toBe(false);
  });
});
