import type { Member } from "../domain/association.ts";
import { NotFoundError } from "../domain/errors.ts";
import type { BookingPolicy } from "../domain/policy.ts";
import type { Room } from "../domain/room.ts";
import { overlaps, parisTime, type Slot, slot } from "../domain/slot.ts";
import type { BookingReader } from "../ports/bookings.ts";
import type { ExternalCalendar } from "../ports/calendar.ts";
import type { AssociationDirectory } from "../ports/directory.ts";
import type { RoomCatalog } from "../ports/rooms.ts";
import type { Clock } from "../ports/system.ts";

export type SearchSlotsQuery = {
  /** YYYY-MM-DD, Paris time. */
  readonly day: string;
  readonly durationMinutes: number;
  readonly attendees: number;
  readonly roomId?: string;
};

export type FreeSlot = { readonly room: Room; readonly slot: Slot };

export type SearchSlotsDeps = {
  readonly rooms: RoomCatalog;
  readonly reader: Pick<BookingReader, "listForRoom">;
  readonly associations: AssociationDirectory;
  readonly calendar: ExternalCalendar;
  readonly clock: Clock;
  readonly policy: BookingPolicy;
};

const STEP_MINUTES = 30;
const MAX_RESULTS = 10;

export class SearchSlots {
  readonly #deps: SearchSlotsDeps;

  constructor(deps: SearchSlotsDeps) {
    this.#deps = deps;
  }

  async execute(member: Member, query: SearchSlotsQuery): Promise<FreeSlot[]> {
    const { rooms, reader, associations, calendar, clock, policy } = this.#deps;
    const association = await associations.findById(member.associationId);
    if (association === null) {
      throw new NotFoundError("association");
    }
    const wholeDay = slot(parisTime(query.day, 0), parisTime(query.day, 1440));
    const busy =
      association.calendarUrl === null
        ? []
        : await calendar.busySlots(association.calendarUrl, wholeDay);
    const candidates = query.roomId === undefined ? await rooms.list() : await this.#one(query.roomId);
    const now = clock.now();
    const free: FreeSlot[] = [];
    for (const room of candidates) {
      const existing = await reader.listForRoom(room.id, wholeDay);
      for (let start = room.opensAt; start + query.durationMinutes <= room.closesAt; start += STEP_MINUTES) {
        const candidate = slot(
          parisTime(query.day, start),
          parisTime(query.day, start + query.durationMinutes),
        );
        const available =
          candidate.start >= now &&
          !busy.some((event) => overlaps(event, candidate)) &&
          policy.violations({ room, slot: candidate, attendees: query.attendees }, { existing })
            .length === 0;
        if (available) {
          free.push({ room, slot: candidate });
        }
        if (free.length === MAX_RESULTS) {
          return free;
        }
      }
    }
    return free;
  }

  async #one(roomId: string): Promise<Room[]> {
    const room = await this.#deps.rooms.findById(roomId);
    if (room === null) {
      throw new NotFoundError("room");
    }
    return [room];
  }
}
