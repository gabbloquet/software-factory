import type { Member } from "../domain/association.ts";
import type { Booking } from "../domain/booking.ts";
import type { Room } from "../domain/room.ts";

/** Best effort: never throws. An implementation logs its own failures. */
export interface Notifier {
  bookingConfirmed(booking: Booking, room: Room, to: Member): Promise<void>;
  bookingCancelled(booking: Booking, room: Room, to: Member): Promise<void>;
}
