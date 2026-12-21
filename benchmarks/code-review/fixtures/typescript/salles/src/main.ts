import { IcalCalendar } from "./adapters/calendar/ical.ts";
import { SqliteBookings } from "./adapters/db/bookings.ts";
import { openDatabase } from "./adapters/db/database.ts";
import { SqliteAssociations, SqliteMembers } from "./adapters/db/directory.ts";
import { SqliteRooms } from "./adapters/db/rooms.ts";
import { SqliteAssistantUsage } from "./adapters/db/usage.ts";
import { createHttpServer } from "./adapters/http/server.ts";
import { MistralLanguageModel } from "./adapters/llm/mistral.ts";
import { HttpMailNotifier } from "./adapters/mail/http-mailer.ts";
import { RandomIds, SystemClock } from "./adapters/system/clock.ts";
import { JsonLogger } from "./adapters/system/logger.ts";
import { AskAssistant } from "./app/ask-assistant.ts";
import { AssistantTools } from "./app/assistant-tools.ts";
import { BookRoom } from "./app/book-room.ts";
import { CancelBooking } from "./app/cancel-booking.ts";
import { ListBookings } from "./app/list-bookings.ts";
import { SearchSlots } from "./app/search-slots.ts";
import { loadConfig } from "./config/env.ts";
import { assistantLimits, assistantModel } from "./config/models.ts";
import { BookingPolicy } from "./domain/policy.ts";
import { defaultRules } from "./domain/rules.ts";
import { bookingAssistant } from "./prompts/booking-assistant.ts";

const config = loadConfig(process.env);
const logger = new JsonLogger();
const clock = new SystemClock();
const db = openDatabase(config.databasePath);

const bookings = new SqliteBookings(db);
const rooms = new SqliteRooms(db);
const associations = new SqliteAssociations(db);
const members = new SqliteMembers(db, clock);
const policy = new BookingPolicy(defaultRules);
const notifier = new HttpMailNotifier({ ...config.mail, logger });
const calendar = new IcalCalendar({ allowedHosts: config.calendarAllowedHosts });

const listBookings = new ListBookings(bookings);
const searchSlots = new SearchSlots({
  rooms,
  reader: bookings,
  associations,
  calendar,
  clock,
  policy,
});

const server = createHttpServer({
  members,
  listBookings,
  searchSlots,
  bookRoom: new BookRoom({
    rooms,
    reader: bookings,
    writer: bookings,
    ids: new RandomIds(),
    notifier,
    policy,
  }),
  cancelBooking: new CancelBooking({ reader: bookings, writer: bookings, rooms, members, notifier }),
  askAssistant: new AskAssistant({
    model: new MistralLanguageModel({ apiKey: config.mistralApiKey, model: assistantModel, logger }),
    prompt: bookingAssistant,
    tools: new AssistantTools({ searchSlots, listBookings, rooms }),
    associations,
    usage: new SqliteAssistantUsage(db),
    clock,
    limits: assistantLimits,
  }),
  logger,
});

server.listen(config.port, () => logger.info("listening", { port: config.port }));
