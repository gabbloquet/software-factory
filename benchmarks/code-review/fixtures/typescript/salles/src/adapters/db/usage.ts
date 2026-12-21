import type { DatabaseSync } from "node:sqlite";
import * as z from "zod";
import type { AssistantUsage } from "../../ports/usage.ts";

const Count = z.object({ requests: z.number() });

export class SqliteAssistantUsage implements AssistantUsage {
  readonly #db: DatabaseSync;

  constructor(db: DatabaseSync) {
    this.#db = db;
  }

  async countOn(associationId: string, day: string): Promise<number> {
    const row = this.#db
      .prepare("SELECT requests FROM assistant_usage WHERE association_id = ? AND day = ?")
      .get(associationId, day);
    return row === undefined ? 0 : Count.parse(row).requests;
  }

  async record(associationId: string, day: string): Promise<void> {
    this.#db
      .prepare(
        `INSERT INTO assistant_usage (association_id, day, requests) VALUES (?, ?, 1)
         ON CONFLICT (association_id, day) DO UPDATE SET requests = requests + 1`,
      )
      .run(associationId, day);
  }
}
