import { describe, expect, it } from "vitest";
import { localTime, overlaps, parisTime, slot } from "../../src/domain/slot.ts";

describe("slot", () => {
  it("must end after it starts", () => {
    const at = new Date("2027-03-16T17:00:00Z");
    expect(() => slot(at, at)).toThrow("end after it starts");
  });

  it("touching slots do not overlap", () => {
    const a = slot(new Date("2027-03-16T17:00:00Z"), new Date("2027-03-16T18:00:00Z"));
    const b = slot(new Date("2027-03-16T18:00:00Z"), new Date("2027-03-16T19:00:00Z"));
    expect(overlaps(a, b)).toBe(false);
  });
});

describe("Paris time", () => {
  it("is UTC+1 in winter and UTC+2 in summer", () => {
    expect(parisTime("2027-01-12", 18 * 60).toISOString()).toBe("2027-01-12T17:00:00.000Z");
    expect(parisTime("2027-07-12", 18 * 60).toISOString()).toBe("2027-07-12T16:00:00.000Z");
  });

  it("reads the local day and time of an instant", () => {
    expect(localTime(new Date("2027-07-12T22:30:00Z"))).toEqual({
      day: "2027-07-13",
      minutes: 30,
    });
  });
});
