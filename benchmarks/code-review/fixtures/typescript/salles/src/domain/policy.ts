import type { Booking } from "./booking.ts";
import type { Room } from "./room.ts";
import type { Slot } from "./slot.ts";

export type Candidate = {
  readonly room: Room;
  readonly slot: Slot;
  readonly attendees: number;
};

export type BookingContext = {
  /** Active bookings of the same room that may overlap the candidate. */
  readonly existing: readonly Booking[];
};

export interface BookingRule {
  readonly name: string;
  /** Why the candidate breaks the rule, or null when it does not. */
  check(candidate: Candidate, context: BookingContext): string | null;
}

export class BookingPolicy {
  readonly #rules: readonly BookingRule[];

  constructor(rules: readonly BookingRule[]) {
    this.#rules = rules;
  }

  violations(candidate: Candidate, context: BookingContext): string[] {
    return this.#rules
      .map((rule) => rule.check(candidate, context))
      .filter((reason): reason is string => reason !== null);
  }
}
