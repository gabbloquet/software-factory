import { createHash } from "node:crypto";
import type { DatabaseSync } from "node:sqlite";
import * as z from "zod";
import type { Association, Member } from "../../domain/association.ts";
import type { Clock } from "../../ports/system.ts";
import type { AssociationDirectory, MemberDirectory } from "../../ports/directory.ts";

const AssociationRow = z.object({
  id: z.string(),
  name: z.string(),
  daily_assistant_quota: z.number(),
  calendar_url: z.string().nullable(),
});

const MemberRow = z.object({
  id: z.string(),
  association_id: z.string(),
  name: z.string(),
  email: z.string(),
  role: z.enum(["member", "manager"]),
});

function toMember(row: unknown): Member {
  const r = MemberRow.parse(row);
  return { id: r.id, associationId: r.association_id, name: r.name, email: r.email, role: r.role };
}

/** Session tokens are stored hashed: a leaked table gives no usable token. */
export function hashToken(token: string): string {
  return createHash("sha256").update(token).digest("hex");
}

export class SqliteAssociations implements AssociationDirectory {
  readonly #db: DatabaseSync;

  constructor(db: DatabaseSync) {
    this.#db = db;
  }

  async findById(id: string): Promise<Association | null> {
    const row = this.#db
      .prepare("SELECT id, name, daily_assistant_quota, calendar_url FROM associations WHERE id = ?")
      .get(id);
    if (row === undefined) {
      return null;
    }
    const r = AssociationRow.parse(row);
    return {
      id: r.id,
      name: r.name,
      dailyAssistantQuota: r.daily_assistant_quota,
      calendarUrl: r.calendar_url,
    };
  }
}

export class SqliteMembers implements MemberDirectory {
  readonly #db: DatabaseSync;
  readonly #clock: Clock;

  constructor(db: DatabaseSync, clock: Clock) {
    this.#db = db;
    this.#clock = clock;
  }

  async findById(id: string): Promise<Member | null> {
    const row = this.#db
      .prepare("SELECT id, association_id, name, email, role FROM members WHERE id = ?")
      .get(id);
    return row === undefined ? null : toMember(row);
  }

  async findBySessionToken(token: string): Promise<Member | null> {
    const row = this.#db
      .prepare(
        `SELECT m.id, m.association_id, m.name, m.email, m.role
         FROM sessions s JOIN members m ON m.id = s.member_id
         WHERE s.token_hash = ? AND s.expires_at > ?`,
      )
      .get(hashToken(token), this.#clock.now().toISOString());
    return row === undefined ? null : toMember(row);
  }
}
