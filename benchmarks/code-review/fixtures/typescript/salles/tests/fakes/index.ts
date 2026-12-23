import type { Association, Member } from "../../src/domain/association.ts";
import type { Booking } from "../../src/domain/booking.ts";
import type { Room } from "../../src/domain/room.ts";
import { overlaps, type Slot } from "../../src/domain/slot.ts";
import type { BookingReader, BookingWriter } from "../../src/ports/bookings.ts";
import type { ExternalCalendar } from "../../src/ports/calendar.ts";
import type { AssociationDirectory, MemberDirectory } from "../../src/ports/directory.ts";
import type {
  CompletionRequest,
  LanguageModel,
  ModelTurn,
} from "../../src/ports/language-model.ts";
import type { Notifier } from "../../src/ports/notifier.ts";
import type { RoomCatalog } from "../../src/ports/rooms.ts";
import type { Clock, IdGenerator, Logger } from "../../src/ports/system.ts";
import type { AssistantUsage } from "../../src/ports/usage.ts";

export class InMemoryBookings implements BookingReader, BookingWriter {
  readonly #items = new Map<string, Booking>();

  constructor(bookings: readonly Booking[] = []) {
    for (const booking of bookings) {
      this.#items.set(booking.id, structuredClone(booking));
    }
  }

  async findById(id: string): Promise<Booking | null> {
    const booking = this.#items.get(id);
    return booking === undefined ? null : structuredClone(booking);
  }

  async listForRoom(roomId: string, range: Slot): Promise<Booking[]> {
    return [...this.#items.values()]
      .filter((b) => b.roomId === roomId && b.status !== "cancelled" && overlaps(b.slot, range))
      .map((b) => structuredClone(b));
  }

  async listForAssociation(associationId: string): Promise<Booking[]> {
    return [...this.#items.values()]
      .filter((b) => b.associationId === associationId)
      .sort((a, b) => b.slot.start.getTime() - a.slot.start.getTime())
      .map((b) => structuredClone(b));
  }

  async save(booking: Booking): Promise<void> {
    this.#items.set(booking.id, structuredClone(booking));
  }
}

export class InMemoryRooms implements RoomCatalog {
  readonly #rooms: readonly Room[];

  constructor(rooms: readonly Room[]) {
    this.#rooms = rooms;
  }

  async findById(id: string): Promise<Room | null> {
    return this.#rooms.find((room) => room.id === id) ?? null;
  }

  async list(): Promise<Room[]> {
    return [...this.#rooms];
  }
}

export class InMemoryAssociations implements AssociationDirectory {
  readonly #associations: readonly Association[];

  constructor(associations: readonly Association[]) {
    this.#associations = associations;
  }

  async findById(id: string): Promise<Association | null> {
    return this.#associations.find((association) => association.id === id) ?? null;
  }
}

export class InMemoryMembers implements MemberDirectory {
  readonly #members: readonly Member[];
  readonly #sessions: ReadonlyMap<string, string>;

  constructor(members: readonly Member[], sessions: Record<string, string> = {}) {
    this.#members = members;
    this.#sessions = new Map(Object.entries(sessions));
  }

  async findById(id: string): Promise<Member | null> {
    return this.#members.find((member) => member.id === id) ?? null;
  }

  async findBySessionToken(token: string): Promise<Member | null> {
    const id = this.#sessions.get(token);
    return id === undefined ? null : this.findById(id);
  }
}

export class FixedClock implements Clock {
  #now: Date;

  constructor(now: string) {
    this.#now = new Date(now);
  }

  now(): Date {
    return new Date(this.#now);
  }
}

export class SequentialIds implements IdGenerator {
  #next = 1;

  next(): string {
    return `id-${this.#next++}`;
  }
}

export class RecordingNotifier implements Notifier {
  readonly sent: { kind: "confirmed" | "cancelled"; bookingId: string; to: string }[] = [];

  async bookingConfirmed(booking: Booking, _room: Room, to: Member): Promise<void> {
    this.sent.push({ kind: "confirmed", bookingId: booking.id, to: to.email });
  }

  async bookingCancelled(booking: Booking, _room: Room, to: Member): Promise<void> {
    this.sent.push({ kind: "cancelled", bookingId: booking.id, to: to.email });
  }
}

export class StaticCalendar implements ExternalCalendar {
  readonly #busy: readonly Slot[];

  constructor(busy: readonly Slot[] = []) {
    this.#busy = busy;
  }

  async busySlots(_url: string, range: Slot): Promise<Slot[]> {
    return this.#busy.filter((event) => overlaps(event, range));
  }
}

export class InMemoryUsage implements AssistantUsage {
  readonly #counts = new Map<string, number>();

  async countOn(associationId: string, day: string): Promise<number> {
    return this.#counts.get(`${associationId}/${day}`) ?? 0;
  }

  async record(associationId: string, day: string): Promise<void> {
    const key = `${associationId}/${day}`;
    this.#counts.set(key, (this.#counts.get(key) ?? 0) + 1);
  }
}

/** Plays back a script of turns and keeps every request it received. */
export class ScriptedModel implements LanguageModel {
  readonly requests: CompletionRequest[] = [];
  readonly #turns: ModelTurn[];

  constructor(turns: ModelTurn[]) {
    this.#turns = [...turns];
  }

  async complete(request: CompletionRequest): Promise<ModelTurn> {
    this.requests.push(structuredClone(request));
    const turn = this.#turns.shift();
    if (turn === undefined) {
      throw new Error("the script has no more turns");
    }
    return turn;
  }
}

export class MemoryLogger implements Logger {
  readonly entries: { level: string; event: string; fields: Record<string, unknown> }[] = [];

  info(event: string, fields: Record<string, unknown> = {}): void {
    this.entries.push({ level: "info", event, fields });
  }

  warn(event: string, fields: Record<string, unknown> = {}): void {
    this.entries.push({ level: "warn", event, fields });
  }

  error(event: string, fields: Record<string, unknown> = {}): void {
    this.entries.push({ level: "error", event, fields });
  }
}
