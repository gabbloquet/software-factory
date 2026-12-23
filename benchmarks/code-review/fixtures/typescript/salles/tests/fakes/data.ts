import type { Association, Member } from "../../src/domain/association.ts";
import type { Booking } from "../../src/domain/booking.ts";
import type { Room } from "../../src/domain/room.ts";
import { slot } from "../../src/domain/slot.ts";

export const greatHall: Room = {
  id: "room-great-hall",
  name: "Great hall",
  capacity: 80,
  opensAt: 8 * 60,
  closesAt: 22 * 60,
  equipment: ["projector", "sound system"],
};

export const smallRoom: Room = {
  id: "room-small",
  name: "Small room",
  capacity: 12,
  opensAt: 9 * 60,
  closesAt: 20 * 60,
  equipment: [],
};

export const chess: Association = {
  id: "assoc-chess",
  name: "Chess club",
  dailyAssistantQuota: 3,
  calendarUrl: null,
};

export const choir: Association = {
  id: "assoc-choir",
  name: "Neighbourhood choir",
  dailyAssistantQuota: 3,
  calendarUrl: "https://calendar.example.org/choir.ics",
};

export const alice: Member = {
  id: "member-alice",
  associationId: chess.id,
  name: "Alice",
  email: "alice@example.org",
  role: "member",
};

export const bruno: Member = {
  id: "member-bruno",
  associationId: chess.id,
  name: "Bruno",
  email: "bruno@example.org",
  role: "manager",
};

export const chloe: Member = {
  id: "member-chloe",
  associationId: chess.id,
  name: "Chloé",
  email: "chloe@example.org",
  role: "member",
};

export const dara: Member = {
  id: "member-dara",
  associationId: choir.id,
  name: "Dara",
  email: "dara@example.org",
  role: "manager",
};

/** Tuesday 2027-03-16, 18:00 to 20:00 in Paris (UTC+1). */
export const tuesdayEvening = slot(
  new Date("2027-03-16T17:00:00Z"),
  new Date("2027-03-16T19:00:00Z"),
);

export function booking(overrides: Partial<Booking> = {}): Booking {
  return {
    id: "booking-1",
    roomId: greatHall.id,
    associationId: chess.id,
    requestedBy: alice.id,
    slot: tuesdayEvening,
    attendees: 30,
    status: "confirmed",
    ...overrides,
  };
}
