import { randomUUID } from "node:crypto";
import type { Clock, IdGenerator } from "../../ports/system.ts";

export class SystemClock implements Clock {
  now(): Date {
    return new Date();
  }
}

export class RandomIds implements IdGenerator {
  next(): string {
    return randomUUID();
  }
}
