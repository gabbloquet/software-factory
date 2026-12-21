import type { AddressInfo } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { createHttpServer } from "../../src/adapters/http/server.ts";
import { AskAssistant } from "../../src/app/ask-assistant.ts";
import { AssistantTools } from "../../src/app/assistant-tools.ts";
import { BookRoom } from "../../src/app/book-room.ts";
import { CancelBooking } from "../../src/app/cancel-booking.ts";
import { ListBookings } from "../../src/app/list-bookings.ts";
import { SearchSlots } from "../../src/app/search-slots.ts";
import { BookingPolicy } from "../../src/domain/policy.ts";
import { defaultRules } from "../../src/domain/rules.ts";
import { bookingAssistant } from "../../src/prompts/booking-assistant.ts";
import { alice, booking, chess, greatHall } from "../fakes/data.ts";
import {
  FixedClock,
  InMemoryAssociations,
  InMemoryBookings,
  InMemoryMembers,
  InMemoryRooms,
  InMemoryUsage,
  MemoryLogger,
  RecordingNotifier,
  ScriptedModel,
  SequentialIds,
  StaticCalendar,
} from "../fakes/index.ts";

let close: (() => void) | undefined;

afterEach(() => close?.());

async function start(): Promise<string> {
  const bookings = new InMemoryBookings([booking()]);
  const rooms = new InMemoryRooms([greatHall]);
  const members = new InMemoryMembers([alice], { "alice-token": alice.id });
  const associations = new InMemoryAssociations([chess]);
  const clock = new FixedClock("2027-03-15T09:00:00Z");
  const policy = new BookingPolicy(defaultRules);
  const notifier = new RecordingNotifier();
  const listBookings = new ListBookings(bookings);
  const searchSlots = new SearchSlots({ rooms, reader: bookings, associations, calendar: new StaticCalendar(), clock, policy });
  const server = createHttpServer({
    members,
    listBookings,
    searchSlots,
    bookRoom: new BookRoom({ rooms, reader: bookings, writer: bookings, ids: new SequentialIds(), notifier, policy }),
    cancelBooking: new CancelBooking({ reader: bookings, writer: bookings, rooms, members, notifier }),
    askAssistant: new AskAssistant({
      model: new ScriptedModel([{ kind: "answer", reply: "Hello" }]),
      prompt: bookingAssistant,
      tools: new AssistantTools({ searchSlots, listBookings, rooms }),
      associations,
      usage: new InMemoryUsage(),
      clock,
      limits: { maxOutputTokens: 800, maxToolCalls: 5 },
    }),
    logger: new MemoryLogger(),
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  close = () => server.close();
  return `http://127.0.0.1:${(server.address() as AddressInfo).port}`;
}

const auth = { authorization: "Bearer alice-token", "content-type": "application/json" };

describe("HTTP adapter", () => {
  it("requires a session token", async () => {
    const base = await start();
    expect((await fetch(`${base}/bookings`)).status).toBe(401);
    expect((await fetch(`${base}/bookings`, { headers: { authorization: "Bearer wrong" } })).status).toBe(401);
  });

  it("lists the member's bookings", async () => {
    const base = await start();
    const response = await fetch(`${base}/bookings`, { headers: auth });
    expect(await response.json()).toMatchObject([{ id: "booking-1", status: "confirmed" }]);
  });

  it("rejects an invalid body with the names of the fields", async () => {
    const base = await start();
    const response = await fetch(`${base}/bookings`, {
      method: "POST",
      headers: auth,
      body: JSON.stringify({ roomId: greatHall.id, start: "tomorrow", attendees: 0 }),
    });
    expect(response.status).toBe(400);
    expect((await response.json()).error).toBe("invalid fields: start, end, attendees");
  });

  it("maps a domain conflict to 409", async () => {
    const base = await start();
    const response = await fetch(`${base}/bookings`, {
      method: "POST",
      headers: auth,
      body: JSON.stringify({ roomId: greatHall.id, start: "2027-03-16T17:00:00Z", end: "2027-03-16T18:00:00Z", attendees: 10 }),
    });
    expect(response.status).toBe(409);
  });

  it("answers through the assistant", async () => {
    const base = await start();
    const response = await fetch(`${base}/assistant`, { method: "POST", headers: auth, body: JSON.stringify({ request: "Hi" }) });
    expect(await response.json()).toEqual({ reply: "Hello", proposals: [] });
  });
});
