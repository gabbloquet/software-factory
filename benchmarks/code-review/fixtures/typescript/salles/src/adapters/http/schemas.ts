import * as z from "zod";

export const BookRequest = z.object({
  roomId: z.string().min(1),
  start: z.iso.datetime({ offset: true }),
  end: z.iso.datetime({ offset: true }),
  attendees: z.number().int().min(1).max(1000),
});

export const SearchRequest = z.object({
  day: z.iso.date(),
  durationMinutes: z.number().int().min(30).max(240),
  attendees: z.number().int().min(1).max(1000),
  roomId: z.string().min(1).optional(),
});

export const AssistantRequest = z.object({
  request: z.string().trim().min(1).max(2000),
});
