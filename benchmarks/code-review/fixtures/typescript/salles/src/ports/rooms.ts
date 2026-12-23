import type { Room } from "../domain/room.ts";

export interface RoomCatalog {
  /** The room with this id, or null when there is none. */
  findById(id: string): Promise<Room | null>;
  list(): Promise<Room[]>;
}
