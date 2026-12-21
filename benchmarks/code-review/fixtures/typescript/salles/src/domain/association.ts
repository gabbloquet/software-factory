export type Role = "member" | "manager";

export type Member = {
  readonly id: string;
  readonly associationId: string;
  readonly name: string;
  readonly email: string;
  readonly role: Role;
};

export type Association = {
  readonly id: string;
  readonly name: string;
  readonly dailyAssistantQuota: number;
  /** The association's own calendar (iCal), whose events make it unavailable. */
  readonly calendarUrl: string | null;
};
