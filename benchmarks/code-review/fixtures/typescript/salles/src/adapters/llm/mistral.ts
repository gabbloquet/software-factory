import * as z from "zod";
import { UpstreamError } from "../../domain/errors.ts";
import type {
  ChatMessage,
  CompletionRequest,
  LanguageModel,
  ModelTurn,
  ToolCall,
} from "../../ports/language-model.ts";
import type { Logger } from "../../ports/system.ts";

const ENDPOINT = "https://api.mistral.ai/v1/chat/completions";

const ChatResponse = z.object({
  model: z.string(),
  usage: z.object({ prompt_tokens: z.number(), completion_tokens: z.number() }),
  choices: z
    .array(
      z.object({
        finish_reason: z.string(),
        message: z.object({
          content: z.string().nullable().optional(),
          tool_calls: z
            .array(
              z.object({
                id: z.string(),
                function: z.object({ name: z.string(), arguments: z.string() }),
              }),
            )
            .nullable()
            .optional(),
        }),
      }),
    )
    .min(1),
});

const Answer = z.object({ reply: z.string().min(1) });

const ANSWER_SCHEMA = {
  type: "object",
  properties: { reply: { type: "string" } },
  required: ["reply"],
  additionalProperties: false,
};

export type MistralOptions = {
  readonly apiKey: string;
  readonly model: { readonly id: string; readonly timeoutMs: number; readonly maxRetries: number };
  readonly logger: Logger;
  readonly fetch?: typeof fetch;
  readonly sleep?: (ms: number) => Promise<void>;
};

class Retryable extends Error {}

export class MistralLanguageModel implements LanguageModel {
  readonly #options: MistralOptions;
  readonly #fetch: typeof fetch;
  readonly #sleep: (ms: number) => Promise<void>;

  constructor(options: MistralOptions) {
    this.#options = options;
    this.#fetch = options.fetch ?? fetch;
    this.#sleep = options.sleep ?? ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  }

  async complete(request: CompletionRequest): Promise<ModelTurn> {
    const { model, logger } = this.#options;
    const started = performance.now();
    const trace = {
      prompt: request.prompt.name,
      promptVersion: request.prompt.version,
      model: model.id,
    };
    for (let attempt = 0; ; attempt++) {
      try {
        const body = await this.#call(request);
        const turn = toTurn(body);
        logger.info("llm_call", {
          ...trace,
          attempts: attempt + 1,
          inputTokens: body.usage.prompt_tokens,
          outputTokens: body.usage.completion_tokens,
          latencyMs: Math.round(performance.now() - started),
          outcome: turn.kind,
        });
        return turn;
      } catch (error) {
        if (error instanceof Retryable && attempt < model.maxRetries) {
          await this.#sleep(500 * 2 ** attempt);
          continue;
        }
        logger.warn("llm_call", {
          ...trace,
          attempts: attempt + 1,
          latencyMs: Math.round(performance.now() - started),
          outcome: "error",
          reason: error instanceof Error ? error.message : String(error),
        });
        throw error instanceof UpstreamError
          ? error
          : new UpstreamError("language model", error instanceof Error ? error.message : "failed");
      }
    }
  }

  async #call(request: CompletionRequest): Promise<z.infer<typeof ChatResponse>> {
    let response: Response;
    try {
      response = await this.#fetch(ENDPOINT, {
        method: "POST",
        headers: {
          authorization: `Bearer ${this.#options.apiKey}`,
          "content-type": "application/json",
        },
        body: JSON.stringify({
          model: this.#options.model.id,
          messages: request.messages.map(toMistral),
          tools: request.tools.map((tool) => ({
            type: "function",
            function: {
              name: tool.name,
              description: tool.description,
              parameters: tool.parameters,
            },
          })),
          max_tokens: request.maxOutputTokens,
          response_format: {
            type: "json_schema",
            json_schema: { name: "assistant_answer", schema: ANSWER_SCHEMA, strict: true },
          },
        }),
        signal: AbortSignal.timeout(this.#options.model.timeoutMs),
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "TimeoutError") {
        throw new Retryable("timed out");
      }
      throw new UpstreamError("language model", "unreachable");
    }
    if (response.status === 429 || response.status >= 500) {
      throw new Retryable(`status ${response.status}`);
    }
    if (!response.ok) {
      throw new UpstreamError("language model", `status ${response.status}`);
    }
    const parsed = ChatResponse.safeParse(await response.json());
    if (!parsed.success) {
      throw new UpstreamError("language model", "unexpected response shape");
    }
    return parsed.data;
  }
}

function toMistral(message: ChatMessage): Record<string, unknown> {
  switch (message.role) {
    case "assistant":
      return {
        role: "assistant",
        content: message.content,
        tool_calls: message.toolCalls.map((call) => ({
          id: call.id,
          type: "function",
          function: { name: call.name, arguments: JSON.stringify(call.arguments) },
        })),
      };
    case "tool":
      return {
        role: "tool",
        tool_call_id: message.toolCallId,
        name: message.name,
        content: message.content,
      };
    default:
      return { role: message.role, content: message.content };
  }
}

function parseJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

function toTurn(body: z.infer<typeof ChatResponse>): ModelTurn {
  const [choice] = body.choices;
  if (choice === undefined) {
    throw new UpstreamError("language model", "no choice");
  }
  const calls: ToolCall[] = (choice.message.tool_calls ?? []).map((call) => ({
    id: call.id,
    name: call.function.name,
    arguments: parseJson(call.function.arguments),
  }));
  if (calls.length > 0) {
    return {
      kind: "tool_calls",
      calls,
      message: { role: "assistant", content: choice.message.content ?? "", toolCalls: calls },
    };
  }
  const answer = Answer.safeParse(parseJson(choice.message.content ?? ""));
  if (!answer.success) {
    throw new UpstreamError("language model", "answer does not match its schema");
  }
  return { kind: "answer", reply: answer.data.reply };
}
