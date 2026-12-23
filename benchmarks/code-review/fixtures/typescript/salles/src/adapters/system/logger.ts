import type { Logger } from "../../ports/system.ts";

/** One JSON object per line on stdout. */
export class JsonLogger implements Logger {
  readonly #write: (line: string) => void;

  constructor(write: (line: string) => void = (line) => process.stdout.write(`${line}\n`)) {
    this.#write = write;
  }

  info(event: string, fields: Record<string, unknown> = {}): void {
    this.#log("info", event, fields);
  }

  warn(event: string, fields: Record<string, unknown> = {}): void {
    this.#log("warn", event, fields);
  }

  error(event: string, fields: Record<string, unknown> = {}): void {
    this.#log("error", event, fields);
  }

  #log(level: string, event: string, fields: Record<string, unknown>): void {
    this.#write(JSON.stringify({ time: new Date().toISOString(), level, event, ...fields }));
  }
}
