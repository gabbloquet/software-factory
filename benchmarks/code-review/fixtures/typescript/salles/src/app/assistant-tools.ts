import type { Member } from "../domain/association.ts";
import { isActive } from "../domain/booking.ts";
import { DomainError, InvalidRequestError } from "../domain/errors.ts";
import { slot } from "../domain/slot.ts";
import type { ToolCall, ToolSpec } from "../ports/language-model.ts";
import type { RoomCatalog } from "../ports/rooms.ts";
import type { ListBookings } from "./list-bookings.ts";
import type { SearchSlots } from "./search-slots.ts";

/** A booking the assistant suggests; the member confirms it in the interface. */
export type BookingProposal = {
  readonly roomId: string;
  readonly roomName: string;
  readonly start: string;
  readonly end: string;
  readonly attendees: number;
};

export const assistantToolSpecs: readonly ToolSpec[] = [
  {
    name: "search_slots",
    description: "Find free slots on a day. Times are returned in ISO 8601, UTC.",
    parameters: {
      type: "object",
      properties: {
        day: { type: "string", description: "Day in Paris time, YYYY-MM-DD" },
        durationMinutes: { type: "integer", minimum: 30, maximum: 240 },
        attendees: { type: "integer", minimum: 1 },
        roomId: { type: "string", description: "Only this room" },
      },
      required: ["day", "durationMinutes", "attendees"],
      additionalProperties: false,
    },
  },
  {
    name: "list_my_bookings",
    description: "List the active bookings of the member's association.",
    parameters: { type: "object", properties: {}, additionalProperties: false },
  },
  {
    name: "propose_booking",
    description: "Propose a booking to the member, who confirms it. This does not book anything.",
    parameters: {
      type: "object",
      properties: {
        roomId: { type: "string" },
        start: { type: "string", description: "ISO 8601" },
        end: { type: "string", description: "ISO 8601" },
        attendees: { type: "integer", minimum: 1 },
      },
      required: ["roomId", "start", "end", "attendees"],
      additionalProperties: false,
    },
  },
];

export type AssistantToolsDeps = {
  readonly searchSlots: SearchSlots;
  readonly listBookings: ListBookings;
  readonly rooms: Pick<RoomCatalog, "findById">;
};

/** Runs the assistant's tools with the permissions of the member who made the request. */
export class AssistantTools {
  readonly #deps: AssistantToolsDeps;

  constructor(deps: AssistantToolsDeps) {
    this.#deps = deps;
  }

  async run(
    member: Member,
    call: ToolCall,
    proposals: BookingProposal[],
  ): Promise<Record<string, unknown>> {
    try {
      return await this.#dispatch(member, call, proposals);
    } catch (error) {
      if (error instanceof DomainError) {
        return { error: error.message };
      }
      throw error;
    }
  }

  async #dispatch(
    member: Member,
    call: ToolCall,
    proposals: BookingProposal[],
  ): Promise<Record<string, unknown>> {
    const args = fields(call.arguments);
    switch (call.name) {
      case "search_slots": {
        const roomId = args.get("roomId");
        const free = await this.#deps.searchSlots.execute(member, {
          day: text(args, "day"),
          durationMinutes: integer(args, "durationMinutes", 30, 240),
          attendees: integer(args, "attendees", 1, 1000),
          ...(roomId === undefined ? {} : { roomId: text(args, "roomId") }),
        });
        return {
          slots: free.map(({ room, slot: free }) => ({
            roomId: room.id,
            room: room.name,
            capacity: room.capacity,
            start: free.start.toISOString(),
            end: free.end.toISOString(),
          })),
        };
      }
      case "list_my_bookings": {
        const bookings = await this.#deps.listBookings.execute(member);
        return {
          bookings: bookings.filter(isActive).map((booking) => ({
            id: booking.id,
            roomId: booking.roomId,
            start: booking.slot.start.toISOString(),
            end: booking.slot.end.toISOString(),
            attendees: booking.attendees,
          })),
        };
      }
      case "propose_booking": {
        const room = await this.#deps.rooms.findById(text(args, "roomId"));
        if (room === null) {
          return { error: "unknown room" };
        }
        const proposed = slot(new Date(text(args, "start")), new Date(text(args, "end")));
        proposals.push({
          roomId: room.id,
          roomName: room.name,
          start: proposed.start.toISOString(),
          end: proposed.end.toISOString(),
          attendees: integer(args, "attendees", 1, room.capacity),
        });
        return { proposed: true };
      }
      default:
        return { error: `unknown tool: ${call.name}` };
    }
  }
}

function fields(value: unknown): Map<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new InvalidRequestError("tool arguments must be an object");
  }
  return new Map(Object.entries(value));
}

function text(args: Map<string, unknown>, name: string): string {
  const value = args.get(name);
  if (typeof value !== "string" || value.length === 0) {
    throw new InvalidRequestError(`${name} must be a non-empty string`);
  }
  return value;
}

function integer(args: Map<string, unknown>, name: string, min: number, max: number): number {
  const value = args.get(name);
  if (typeof value !== "number" || !Number.isInteger(value) || value < min || value > max) {
    throw new InvalidRequestError(`${name} must be an integer from ${min} to ${max}`);
  }
  return value;
}
