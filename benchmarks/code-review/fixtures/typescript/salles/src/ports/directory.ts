import type { Association, Member } from "../domain/association.ts";

export interface AssociationDirectory {
  /** The association with this id, or null when there is none. */
  findById(id: string): Promise<Association | null>;
}

export interface MemberDirectory {
  /** The member with this id, or null when there is none. */
  findById(id: string): Promise<Member | null>;
  /** The member who owns this session token, or null when the token is unknown or expired. */
  findBySessionToken(token: string): Promise<Member | null>;
}
