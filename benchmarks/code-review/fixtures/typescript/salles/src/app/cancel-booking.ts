import type { Member } from "../domain/association.ts";
import { type Booking, belongsTo, canCancel, cancel } from "../domain/booking.ts";
import { ForbiddenError, NotFoundError } from "../domain/errors.ts";
import type { BookingReader, BookingWriter } from "../ports/bookings.ts";
import type { MemberDirectory } from "../ports/directory.ts";
import type { Notifier } from "../ports/notifier.ts";
import type { RoomCatalog } from "../ports/rooms.ts";

export type CancelBookingDeps = {
  readonly reader: Pick<BookingReader, "findById">;
  readonly writer: BookingWriter;
  readonly rooms: Pick<RoomCatalog, "findById">;
  readonly members: Pick<MemberDirectory, "findById">;
  readonly notifier: Notifier;
};

export class CancelBooking {
  readonly #deps: CancelBookingDeps;

  constructor(deps: CancelBookingDeps) {
    this.#deps = deps;
  }

  async execute(member: Member, bookingId: string): Promise<Booking> {
    const { reader, writer, rooms, members, notifier } = this.#deps;
    const booking = await reader.findById(bookingId);
    // Another association's booking is reported as missing, so that ids cannot be probed.
    if (booking === null || !belongsTo(member, booking)) {
      throw new NotFoundError("booking");
    }
    if (!canCancel(member, booking)) {
      throw new ForbiddenError("only a manager can cancel another member's booking");
    }
    const cancelled = cancel(booking);
    await writer.save(cancelled);
    const room = await rooms.findById(cancelled.roomId);
    const requester = await members.findById(cancelled.requestedBy);
    if (room !== null && requester !== null) {
      await notifier.bookingCancelled(cancelled, room, requester);
    }
    return cancelled;
  }
}
