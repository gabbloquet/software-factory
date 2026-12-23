import { beforeEach, describe, expect, it } from "vitest";
import type { DatabaseSync } from "node:sqlite";
import { SqliteBookings } from "../../src/adapters/db/bookings.ts";
import { openDatabase } from "../../src/adapters/db/database.ts";
import { hashToken, SqliteAssociations, SqliteMembers } from "../../src/adapters/db/directory.ts";
import { SqliteRooms } from "../../src/adapters/db/rooms.ts";
import { SqliteAssistantUsage } from "../../src/adapters/db/usage.ts";
import { slot } from "../../src/domain/slot.ts";
import { alice, booking, chess, greatHall, tuesdayEvening } from "../fakes/data.ts";
import { FixedClock } from "../fakes/index.ts";

let db: DatabaseSync;

beforeEach(() => {
  db = openDatabase(":memory:");
  db.prepare("INSERT INTO associations VALUES (?, ?, ?, ?)").run(chess.id, chess.name, 3, null);
  db.prepare("INSERT INTO members VALUES (?, ?, ?, ?, ?)").run(alice.id, chess.id, alice.name, alice.email, alice.role);
  db.prepare("INSERT INTO rooms VALUES (?, ?, ?, ?, ?, ?)").run(
    greatHall.id,
    greatHall.name,
    greatHall.capacity,
    greatHall.opensAt,
    greatHall.closesAt,
    JSON.stringify(greatHall.equipment),
  );
});

describe("SQLite bookings", () => {
  it("saves and finds a booking, and returns null for an unknown id", async () => {
    const store = new SqliteBookings(db);
    await store.save(booking());
    expect(await store.findById("booking-1")).toEqual(booking());
    expect(await store.findById("nope")).toBeNull();
  });

  it("lists the active bookings that overlap a range", async () => {
    const store = new SqliteBookings(db);
    await store.save(booking());
    await store.save(booking({ id: "booking-2", status: "cancelled" }));
    const touching = slot(tuesdayEvening.end, new Date("2027-03-16T20:00:00Z"));
    expect((await store.listForRoom(greatHall.id, tuesdayEvening)).map((b) => b.id)).toEqual(["booking-1"]);
    expect(await store.listForRoom(greatHall.id, touching)).toEqual([]);
  });

  it("updates the status when saved again", async () => {
    const store = new SqliteBookings(db);
    await store.save(booking());
    await store.save(booking({ status: "cancelled" }));
    expect((await store.findById("booking-1"))?.status).toBe("cancelled");
  });
});

describe("SQLite directory", () => {
  it("reads rooms and associations", async () => {
    expect(await new SqliteRooms(db).findById(greatHall.id)).toEqual(greatHall);
    expect(await new SqliteAssociations(db).findById(chess.id)).toEqual(chess);
  });

  it("finds a member by an unexpired session token, stored hashed", async () => {
    db.prepare("INSERT INTO sessions VALUES (?, ?, ?)").run(hashToken("secret-token"), alice.id, "2027-03-20T00:00:00Z");
    const members = new SqliteMembers(db, new FixedClock("2027-03-15T09:00:00Z"));
    expect(await members.findBySessionToken("secret-token")).toEqual(alice);
    expect(await members.findBySessionToken("other")).toBeNull();
    const later = new SqliteMembers(db, new FixedClock("2027-03-21T09:00:00Z"));
    expect(await later.findBySessionToken("secret-token")).toBeNull();
  });
});

describe("SQLite assistant usage", () => {
  it("counts requests per association and day", async () => {
    const usage = new SqliteAssistantUsage(db);
    await usage.record(chess.id, "2027-03-15");
    await usage.record(chess.id, "2027-03-15");
    expect(await usage.countOn(chess.id, "2027-03-15")).toBe(2);
    expect(await usage.countOn(chess.id, "2027-03-16")).toBe(0);
  });
});
