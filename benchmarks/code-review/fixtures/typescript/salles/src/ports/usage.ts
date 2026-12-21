export interface AssistantUsage {
  /** Requests made to the assistant by the association on `day` (YYYY-MM-DD, Paris time). */
  countOn(associationId: string, day: string): Promise<number>;
  record(associationId: string, day: string): Promise<void>;
}
