import type { Member } from "../../domain/association.ts";
import type { Booking } from "../../domain/booking.ts";
import type { Room } from "../../domain/room.ts";
import { TIME_ZONE } from "../../domain/slot.ts";
import type { Notifier } from "../../ports/notifier.ts";
import type { Logger } from "../../ports/system.ts";

export type MailerOptions = {
  readonly endpoint: string;
  readonly apiKey: string;
  readonly from: string;
  readonly logger: Logger;
  readonly timeoutMs?: number;
  readonly fetch?: typeof fetch;
};

const when = new Intl.DateTimeFormat("en-GB", {
  timeZone: TIME_ZONE,
  dateStyle: "full",
  timeStyle: "short",
});

/** Sends notifications through a transactional e-mail HTTP API. */
export class HttpMailNotifier implements Notifier {
  readonly #options: MailerOptions;
  readonly #fetch: typeof fetch;

  constructor(options: MailerOptions) {
    this.#options = options;
    this.#fetch = options.fetch ?? fetch;
  }

  bookingConfirmed(booking: Booking, room: Room, to: Member): Promise<void> {
    return this.#send(
      to,
      `Booking confirmed: ${room.name}`,
      `${room.name} is booked for ${booking.attendees} people on ${when.format(booking.slot.start)}.`,
    );
  }

  bookingCancelled(booking: Booking, room: Room, to: Member): Promise<void> {
    return this.#send(
      to,
      `Booking cancelled: ${room.name}`,
      `Your booking of ${room.name} on ${when.format(booking.slot.start)} is cancelled.`,
    );
  }

  async #send(to: Member, subject: string, text: string): Promise<void> {
    let status: number;
    try {
      const response = await this.#fetch(this.#options.endpoint, {
        method: "POST",
        headers: {
          authorization: `Bearer ${this.#options.apiKey}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({ from: this.#options.from, to: to.email, subject, text }),
        signal: AbortSignal.timeout(this.#options.timeoutMs ?? 10_000),
      });
      status = response.status;
    } catch {
      status = 0;
    }
    if (status < 200 || status >= 300) {
      // A booking stays valid when its notification fails: the failure is logged, not raised.
      this.#options.logger.warn("mail_failed", { subject, status });
    }
  }
}
