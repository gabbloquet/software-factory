import { describe, expect, it } from "vitest";
import { BookRoom } from "../../src/app/book-room.ts";
import { CancelBooking } from "../../src/app/cancel-booking.ts";
import { BookingPolicy } from "../../src/domain/policy.ts";
import { defaultRules } from "../../src/domain/rules.ts";
import { alice, booking, bruno, chloe, dara, greatHall, tuesdayEvening } from "../fakes/data.ts";
import {
  InMemoryBookings,
  InMemoryMembers,
  InMemoryRooms,
  RecordingNotifier,
  SequentialIds,
} from "../fakes/index.ts";

function bookRoom(bookings = new InMemoryBookings()) {
  const notifier = new RecordingNotifier();
  const useCase = new BookRoom({
    rooms: new InMemoryRooms([greatHall]),
    reader: bookings,
    writer: bookings,
    ids: new SequentialIds(),
    notifier,
    policy: new BookingPolicy(defaultRules),
  });
  return { useCase, bookings, notifier };
}

function cancelBooking(bookings: InMemoryBookings) {
  const notifier = new RecordingNotifier();
  const useCase = new CancelBooking({
    reader: bookings,
    writer: bookings,
    rooms: new InMemoryRooms([greatHall]),
    members: new InMemoryMembers([alice, bruno, chloe, dara]),
    notifier,
  });
  return { useCase, notifier };
}

describe("book a room", () => {
  it("books for the member's association and notifies the member", async () => {
    const { useCase, bookings, notifier } = bookRoom();
    const booked = await useCase.execute(alice, {
      roomId: greatHall.id,
      slot: tuesdayEvening,
      attendees: 30,
    });
    expect(booked).toMatchObject({ associationId: alice.associationId, requestedBy: alice.id, status: "confirmed" });
    expect(await bookings.findById(booked.id)).toEqual(booked);
    expect(notifier.sent).toEqual([{ kind: "confirmed", bookingId: booked.id, to: alice.email }]);
  });

  it("refuses a slot that is already taken", async () => {
    const { useCase, notifier } = bookRoom(new InMemoryBookings([booking({ associationId: dara.associationId })]));
    await expect(
      useCase.execute(alice, { roomId: greatHall.id, slot: tuesdayEvening, attendees: 10 }),
    ).rejects.toMatchObject({ code: "conflict" });
    expect(notifier.sent).toEqual([]);
  });

  it("refuses an unknown room", async () => {
    const { useCase } = bookRoom();
    await expect(
      useCase.execute(alice, { roomId: "nope", slot: tuesdayEvening, attendees: 10 }),
    ).rejects.toMatchObject({ code: "not_found" });
  });
});

describe("cancel a booking", () => {
  it("lets the member who asked cancel it", async () => {
    const bookings = new InMemoryBookings([booking()]);
    const { useCase, notifier } = cancelBooking(bookings);
    expect((await useCase.execute(alice, "booking-1")).status).toBe("cancelled");
    expect((await bookings.findById("booking-1"))?.status).toBe("cancelled");
    expect(notifier.sent).toEqual([{ kind: "cancelled", bookingId: "booking-1", to: alice.email }]);
  });

  it("lets a manager cancel another member's booking, and tells the member who asked", async () => {
    const { useCase, notifier } = cancelBooking(new InMemoryBookings([booking()]));
    await useCase.execute(bruno, "booking-1");
    expect(notifier.sent[0]?.to).toBe(alice.email);
  });

  it("refuses another member of the association", async () => {
    const bookings = new InMemoryBookings([booking()]);
    const { useCase } = cancelBooking(bookings);
    await expect(useCase.execute(chloe, "booking-1")).rejects.toMatchObject({ code: "forbidden" });
    expect((await bookings.findById("booking-1"))?.status).toBe("confirmed");
  });

  it("reports another association's booking as missing", async () => {
    const { useCase } = cancelBooking(new InMemoryBookings([booking()]));
    await expect(useCase.execute(dara, "booking-1")).rejects.toMatchObject({ code: "not_found" });
  });
});
