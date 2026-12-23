import type { Member } from "../domain/association.ts";
import type { Booking } from "../domain/booking.ts";
import { ConflictError, NotFoundError } from "../domain/errors.ts";
import type { BookingPolicy } from "../domain/policy.ts";
import type { Slot } from "../domain/slot.ts";
import type { BookingReader, BookingWriter } from "../ports/bookings.ts";
import type { Notifier } from "../ports/notifier.ts";
import type { RoomCatalog } from "../ports/rooms.ts";
import type { IdGenerator } from "../ports/system.ts";

export type BookRoomCommand = {
  readonly roomId: string;
  readonly slot: Slot;
  readonly attendees: number;
};

export type BookRoomDeps = {
  readonly rooms: Pick<RoomCatalog, "findById">;
  readonly reader: Pick<BookingReader, "listForRoom">;
  readonly writer: BookingWriter;
  readonly ids: IdGenerator;
  readonly notifier: Notifier;
  readonly policy: BookingPolicy;
};

export class BookRoom {
  readonly #deps: BookRoomDeps;

  constructor(deps: BookRoomDeps) {
    this.#deps = deps;
  }

  async execute(member: Member, command: BookRoomCommand): Promise<Booking> {
    const { rooms, reader, writer, ids, notifier, policy } = this.#deps;
    const room = await rooms.findById(command.roomId);
    if (room === null) {
      throw new NotFoundError("room");
    }
    const existing = await reader.listForRoom(room.id, command.slot);
    const violations = policy.violations(
      { room, slot: command.slot, attendees: command.attendees },
      { existing },
    );
    if (violations.length > 0) {
      throw new ConflictError(violations.join("; "));
    }
    const booking: Booking = {
      id: ids.next(),
      roomId: room.id,
      associationId: member.associationId,
      requestedBy: member.id,
      slot: command.slot,
      attendees: command.attendees,
      status: "confirmed",
    };
    await writer.save(booking);
    await notifier.bookingConfirmed(booking, room, member);
    return booking;
  }
}
