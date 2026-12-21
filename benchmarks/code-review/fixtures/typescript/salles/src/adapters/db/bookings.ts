import type { DatabaseSync } from "node:sqlite";
import * as z from "zod";
import type { Booking } from "../../domain/booking.ts";
import type { Slot } from "../../domain/slot.ts";
import type { BookingReader, BookingWriter } from "../../ports/bookings.ts";

const Row = z.object({
  id: z.string(),
  room_id: z.string(),
  association_id: z.string(),
  requested_by: z.string(),
  starts_at: z.string(),
  ends_at: z.string(),
  attendees: z.number(),
  status: z.enum(["pending", "confirmed", "cancelled"]),
});

function toBooking(row: unknown): Booking {
  const r = Row.parse(row);
  return {
    id: r.id,
    roomId: r.room_id,
    associationId: r.association_id,
    requestedBy: r.requested_by,
    slot: { start: new Date(r.starts_at), end: new Date(r.ends_at) },
    attendees: r.attendees,
    status: r.status,
  };
}

export class SqliteBookings implements BookingReader, BookingWriter {
  readonly #db: DatabaseSync;

  constructor(db: DatabaseSync) {
    this.#db = db;
  }

  async findById(id: string): Promise<Booking | null> {
    const row = this.#db
      .prepare(
        "SELECT id, room_id, association_id, requested_by, starts_at, ends_at, attendees, status FROM bookings WHERE id = ?",
      )
      .get(id);
    return row === undefined ? null : toBooking(row);
  }

  async listForRoom(roomId: string, range: Slot): Promise<Booking[]> {
    return this.#db
      .prepare(
        `SELECT id, room_id, association_id, requested_by, starts_at, ends_at, attendees, status
         FROM bookings
         WHERE room_id = ? AND status != 'cancelled' AND starts_at < ? AND ends_at > ?
         ORDER BY starts_at`,
      )
      .all(roomId, range.end.toISOString(), range.start.toISOString())
      .map(toBooking);
  }

  async listForAssociation(associationId: string): Promise<Booking[]> {
    return this.#db
      .prepare(
        `SELECT id, room_id, association_id, requested_by, starts_at, ends_at, attendees, status
         FROM bookings WHERE association_id = ? ORDER BY starts_at DESC`,
      )
      .all(associationId)
      .map(toBooking);
  }

  async save(booking: Booking): Promise<void> {
    this.#db
      .prepare(
        `INSERT INTO bookings
           (id, room_id, association_id, requested_by, starts_at, ends_at, attendees, status)
         VALUES (?, ?, ?, ?, ?, ?, ?, ?)
         ON CONFLICT (id) DO UPDATE SET status = excluded.status, attendees = excluded.attendees,
           starts_at = excluded.starts_at, ends_at = excluded.ends_at`,
      )
      .run(
        booking.id,
        booking.roomId,
        booking.associationId,
        booking.requestedBy,
        booking.slot.start.toISOString(),
        booking.slot.end.toISOString(),
        booking.attendees,
        booking.status,
      );
  }
}
