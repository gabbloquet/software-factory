import type { Member } from "../domain/association.ts";
import type { Booking } from "../domain/booking.ts";
import type { BookingReader } from "../ports/bookings.ts";

export class ListBookings {
  readonly #reader: Pick<BookingReader, "listForAssociation">;

  constructor(reader: Pick<BookingReader, "listForAssociation">) {
    this.#reader = reader;
  }

  execute(member: Member): Promise<Booking[]> {
    return this.#reader.listForAssociation(member.associationId);
  }
}
