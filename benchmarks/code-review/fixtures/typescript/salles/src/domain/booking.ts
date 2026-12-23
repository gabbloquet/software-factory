import type { Member } from "./association.ts";
import { ConflictError } from "./errors.ts";
import type { Slot } from "./slot.ts";

export type BookingStatus = "pending" | "confirmed" | "cancelled";

export type Booking = {
  readonly id: string;
  readonly roomId: string;
  readonly associationId: string;
  readonly requestedBy: string;
  readonly slot: Slot;
  readonly attendees: number;
  readonly status: BookingStatus;
};

export function isActive(booking: Booking): boolean {
  return booking.status !== "cancelled";
}

export function cancel(booking: Booking): Booking {
  if (!isActive(booking)) {
    throw new ConflictError("this booking is already cancelled");
  }
  return { ...booking, status: "cancelled" };
}

export function belongsTo(member: Member, booking: Booking): boolean {
  return member.associationId === booking.associationId;
}

/** A member cancels their own bookings; a manager cancels any booking of their association. */
export function canCancel(member: Member, booking: Booking): boolean {
  return (
    belongsTo(member, booking) && (booking.requestedBy === member.id || member.role === "manager")
  );
}
