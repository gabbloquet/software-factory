import type { Slot } from "../domain/slot.ts";

export interface ExternalCalendar {
  /**
   * The busy slots of the calendar at `calendarUrl` that overlap `range`; [] when it has none.
   * Throws an UpstreamError when the calendar cannot be read or is not allowed.
   */
  busySlots(calendarUrl: string, range: Slot): Promise<Slot[]>;
}
