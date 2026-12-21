import { isActive } from "./booking.ts";
import type { BookingRule } from "./policy.ts";
import { durationMinutes, localTime, overlaps } from "./slot.ts";

export const withinOpeningHours: BookingRule = {
  name: "opening-hours",
  check({ room, slot }) {
    const start = localTime(slot.start);
    const end = localTime(slot.end);
    if (start.day !== end.day || start.minutes < room.opensAt || end.minutes > room.closesAt) {
      return `${room.name} is open from ${clock(room.opensAt)} to ${clock(room.closesAt)}`;
    }
    return null;
  },
};

export const withinCapacity: BookingRule = {
  name: "capacity",
  check({ room, attendees }) {
    return attendees > room.capacity ? `${room.name} holds at most ${room.capacity} people` : null;
  },
};

export const noOverlap: BookingRule = {
  name: "no-overlap",
  check({ room, slot }, { existing }) {
    const taken = existing.some(
      (booking) => booking.roomId === room.id && isActive(booking) && overlaps(booking.slot, slot),
    );
    return taken ? `${room.name} is already booked at that time` : null;
  },
};

export function maxDuration(minutes: number): BookingRule {
  return {
    name: "max-duration",
    check({ slot }) {
      return durationMinutes(slot) > minutes
        ? `a booking lasts at most ${minutes / 60} hours`
        : null;
    },
  };
}

export const defaultRules: readonly BookingRule[] = [
  withinOpeningHours,
  withinCapacity,
  noOverlap,
  maxDuration(240),
];

function clock(minutes: number): string {
  const hours = String(Math.floor(minutes / 60)).padStart(2, "0");
  return `${hours}:${String(minutes % 60).padStart(2, "0")}`;
}
