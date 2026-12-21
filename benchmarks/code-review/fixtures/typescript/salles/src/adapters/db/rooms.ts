import type { DatabaseSync } from "node:sqlite";
import * as z from "zod";
import type { Room } from "../../domain/room.ts";
import type { RoomCatalog } from "../../ports/rooms.ts";

const Row = z.object({
  id: z.string(),
  name: z.string(),
  capacity: z.number(),
  opens_at: z.number(),
  closes_at: z.number(),
  equipment: z.string(),
});

const Equipment = z.array(z.string());

function toRoom(row: unknown): Room {
  const r = Row.parse(row);
  return {
    id: r.id,
    name: r.name,
    capacity: r.capacity,
    opensAt: r.opens_at,
    closesAt: r.closes_at,
    equipment: Equipment.parse(JSON.parse(r.equipment)),
  };
}

export class SqliteRooms implements RoomCatalog {
  readonly #db: DatabaseSync;

  constructor(db: DatabaseSync) {
    this.#db = db;
  }

  async findById(id: string): Promise<Room | null> {
    const row = this.#db
      .prepare("SELECT id, name, capacity, opens_at, closes_at, equipment FROM rooms WHERE id = ?")
      .get(id);
    return row === undefined ? null : toRoom(row);
  }

  async list(): Promise<Room[]> {
    return this.#db
      .prepare("SELECT id, name, capacity, opens_at, closes_at, equipment FROM rooms ORDER BY name")
      .all()
      .map(toRoom);
  }
}
