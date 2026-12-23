export type Room = {
  readonly id: string;
  readonly name: string;
  readonly capacity: number;
  /** Opening hours, in minutes after local midnight. */
  readonly opensAt: number;
  readonly closesAt: number;
  readonly equipment: readonly string[];
};
