import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type * as z from "zod";
import type { AskAssistant } from "../../app/ask-assistant.ts";
import type { BookRoom } from "../../app/book-room.ts";
import type { CancelBooking } from "../../app/cancel-booking.ts";
import type { ListBookings } from "../../app/list-bookings.ts";
import type { SearchSlots } from "../../app/search-slots.ts";
import type { Member } from "../../domain/association.ts";
import type { Booking } from "../../domain/booking.ts";
import { DomainError } from "../../domain/errors.ts";
import { slot } from "../../domain/slot.ts";
import type { MemberDirectory } from "../../ports/directory.ts";
import type { Logger } from "../../ports/system.ts";
import { AssistantRequest, BookRequest, SearchRequest } from "./schemas.ts";

export type HttpDeps = {
  readonly members: Pick<MemberDirectory, "findBySessionToken">;
  readonly bookRoom: BookRoom;
  readonly cancelBooking: CancelBooking;
  readonly listBookings: ListBookings;
  readonly searchSlots: SearchSlots;
  readonly askAssistant: AskAssistant;
  readonly logger: Logger;
};

const MAX_BODY_BYTES = 64 * 1024;

const STATUS: Record<string, number> = {
  invalid_request: 400,
  forbidden: 403,
  not_found: 404,
  conflict: 409,
  quota_exceeded: 429,
  upstream_unavailable: 502,
};

class HttpError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Json = Record<string, unknown> | readonly unknown[];

function bookingJson(booking: Booking): Record<string, unknown> {
  return {
    id: booking.id,
    roomId: booking.roomId,
    start: booking.slot.start.toISOString(),
    end: booking.slot.end.toISOString(),
    attendees: booking.attendees,
    status: booking.status,
  };
}

async function readJson(request: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const chunk of request) {
    const buffer = Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk));
    size += buffer.length;
    if (size > MAX_BODY_BYTES) {
      throw new HttpError(413, "request body too large");
    }
    chunks.push(buffer);
  }
  try {
    return JSON.parse(Buffer.concat(chunks).toString("utf8"));
  } catch {
    throw new HttpError(400, "the body must be JSON");
  }
}

async function body<T>(request: IncomingMessage, schema: z.ZodType<T>): Promise<T> {
  const parsed = schema.safeParse(await readJson(request));
  if (!parsed.success) {
    const fields = parsed.error.issues.map((issue) => issue.path.join(".") || "body");
    throw new HttpError(400, `invalid fields: ${[...new Set(fields)].join(", ")}`);
  }
  return parsed.data;
}

export function createHttpServer(deps: HttpDeps): Server {
  async function authenticate(request: IncomingMessage): Promise<Member> {
    const header = request.headers.authorization ?? "";
    const token = header.startsWith("Bearer ") ? header.slice(7) : "";
    const member = token === "" ? null : await deps.members.findBySessionToken(token);
    if (member === null) {
      throw new HttpError(401, "sign in first");
    }
    return member;
  }

  async function route(request: IncomingMessage): Promise<[number, Json]> {
    const url = new URL(request.url ?? "/", "http://localhost");
    const member = await authenticate(request);
    const cancel = /^\/bookings\/([\w-]+)$/.exec(url.pathname);

    if (request.method === "GET" && url.pathname === "/bookings") {
      return [200, (await deps.listBookings.execute(member)).map(bookingJson)];
    }
    if (request.method === "POST" && url.pathname === "/bookings") {
      const input = await body(request, BookRequest);
      const booking = await deps.bookRoom.execute(member, {
        roomId: input.roomId,
        slot: slot(new Date(input.start), new Date(input.end)),
        attendees: input.attendees,
      });
      return [201, bookingJson(booking)];
    }
    if (request.method === "DELETE" && cancel?.[1] !== undefined) {
      return [200, bookingJson(await deps.cancelBooking.execute(member, cancel[1]))];
    }
    if (request.method === "POST" && url.pathname === "/slots/search") {
      const input = await body(request, SearchRequest);
      const free = await deps.searchSlots.execute(member, input);
      return [
        200,
        free.map(({ room, slot: found }) => ({
          roomId: room.id,
          room: room.name,
          start: found.start.toISOString(),
          end: found.end.toISOString(),
        })),
      ];
    }
    if (request.method === "POST" && url.pathname === "/assistant") {
      const input = await body(request, AssistantRequest);
      const answer = await deps.askAssistant.execute(member, input.request);
      return [200, { reply: answer.reply, proposals: answer.proposals }];
    }
    throw new HttpError(404, "no such route");
  }

  function send(response: ServerResponse, status: number, payload: Json): void {
    response.writeHead(status, { "content-type": "application/json; charset=utf-8" });
    response.end(JSON.stringify(payload));
  }

  return createServer((request, response) => {
    route(request).then(
      ([status, payload]) => send(response, status, payload),
      (error: unknown) => {
        if (error instanceof HttpError) {
          send(response, error.status, { error: error.message });
        } else if (error instanceof DomainError) {
          send(response, STATUS[error.code] ?? 500, { error: error.message, code: error.code });
        } else {
          deps.logger.error("unhandled_error", {
            route: `${request.method} ${new URL(request.url ?? "/", "http://localhost").pathname}`,
            message: error instanceof Error ? error.message : String(error),
          });
          send(response, 500, { error: "internal error" });
        }
      },
    );
  });
}
