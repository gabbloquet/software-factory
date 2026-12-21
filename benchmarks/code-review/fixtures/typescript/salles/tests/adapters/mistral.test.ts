import { describe, expect, it } from "vitest";
import { MistralLanguageModel } from "../../src/adapters/llm/mistral.ts";
import type { CompletionRequest } from "../../src/ports/language-model.ts";
import { MemoryLogger } from "../fakes/index.ts";

const request: CompletionRequest = {
  prompt: { name: "booking-assistant", version: 1 },
  messages: [{ role: "user", content: "Hello" }],
  tools: [],
  maxOutputTokens: 800,
};

function reply(message: Record<string, unknown>, status = 200): Response {
  return new Response(
    JSON.stringify({
      model: "mistral-medium-2604",
      usage: { prompt_tokens: 120, completion_tokens: 30 },
      choices: [{ finish_reason: "stop", message }],
    }),
    { status, headers: { "content-type": "application/json" } },
  );
}

function model(responses: (() => Response | Promise<Response>)[]) {
  const logger = new MemoryLogger();
  const sent: RequestInit[] = [];
  const waits: number[] = [];
  const llm = new MistralLanguageModel({
    apiKey: "test-key",
    model: { id: "mistral-medium-2604", timeoutMs: 30_000, maxRetries: 2 },
    logger,
    fetch: async (_url, init) => {
      sent.push(init ?? {});
      const next = responses.shift();
      if (next === undefined) {
        throw new Error("no more responses");
      }
      return next();
    },
    sleep: async (ms) => {
      waits.push(ms);
    },
  });
  return { llm, logger, sent, waits };
}

describe("Mistral adapter", () => {
  it("returns a validated answer and traces the call", async () => {
    const { llm, logger, sent } = model([() => reply({ content: '{"reply":"Hi"}' })]);
    expect(await llm.complete(request)).toEqual({ kind: "answer", reply: "Hi" });
    const body = JSON.parse(String(sent[0]?.body));
    expect(body).toMatchObject({ model: "mistral-medium-2604", max_tokens: 800 });
    expect(sent[0]?.signal).toBeInstanceOf(AbortSignal);
    expect(logger.entries).toEqual([
      {
        level: "info",
        event: "llm_call",
        fields: expect.objectContaining({
          prompt: "booking-assistant",
          promptVersion: 1,
          model: "mistral-medium-2604",
          inputTokens: 120,
          outputTokens: 30,
          outcome: "answer",
        }),
      },
    ]);
    expect(JSON.stringify(logger.entries)).not.toContain("Hello");
  });

  it("returns tool calls with their parsed arguments", async () => {
    const { llm } = model([
      () =>
        reply({
          content: "",
          tool_calls: [{ id: "c1", function: { name: "list_my_bookings", arguments: "{}" } }],
        }),
    ]);
    const turn = await llm.complete(request);
    expect(turn).toMatchObject({ kind: "tool_calls", calls: [{ id: "c1", name: "list_my_bookings", arguments: {} }] });
  });

  it("retries twice on 429 and 5xx, with growing waits", async () => {
    const { llm, waits } = model([
      () => new Response("busy", { status: 429 }),
      () => new Response("down", { status: 503 }),
      () => reply({ content: '{"reply":"Hi"}' }),
    ]);
    expect(await llm.complete(request)).toEqual({ kind: "answer", reply: "Hi" });
    expect(waits).toEqual([500, 1000]);
  });

  it("gives up after two retries", async () => {
    const down = () => new Response("down", { status: 503 });
    const { llm, logger } = model([down, down, down]);
    await expect(llm.complete(request)).rejects.toMatchObject({ code: "upstream_unavailable" });
    expect(logger.entries.at(-1)).toMatchObject({ level: "warn", fields: { attempts: 3, outcome: "error" } });
  });

  it("does not retry a 400", async () => {
    const { llm, sent } = model([() => new Response("bad", { status: 400 })]);
    await expect(llm.complete(request)).rejects.toMatchObject({ code: "upstream_unavailable" });
    expect(sent).toHaveLength(1);
  });

  it("retries a timeout", async () => {
    const { llm, sent } = model([
      () => Promise.reject(new DOMException("timed out", "TimeoutError")),
      () => reply({ content: '{"reply":"Hi"}' }),
    ]);
    await llm.complete(request);
    expect(sent).toHaveLength(2);
  });

  it("rejects an answer that does not match its schema", async () => {
    const { llm } = model([() => reply({ content: "Sure! Tuesday works." })]);
    await expect(llm.complete(request)).rejects.toThrow("answer does not match its schema");
  });
});
