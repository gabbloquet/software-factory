import type { Booking } from "../domain/booking.ts";
import type { Slot } from "../domain/slot.ts";

export interface BookingReader {
  /** The booking with this id, or null when there is none. Never throws for a missing id. */
  findById(id: string): Promise<Booking | null>;
  /** Active bookings of the room that overlap `range`. */
  listForRoom(roomId: string, range: Slot): Promise<Booking[]>;
  /** All bookings of the association, most recent first. */
  listForAssociation(associationId: string): Promise<Booking[]>;
}

export interface BookingWriter {
  /** Inserts or replaces the booking. Does not mutate the object it receives. */
  save(booking: Booking): Promise<void>;
}
