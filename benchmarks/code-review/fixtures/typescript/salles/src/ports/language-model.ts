export type PromptRef = { readonly name: string; readonly version: number };

export type ToolSpec = {
  readonly name: string;
  readonly description: string;
  /** JSON Schema of the arguments. */
  readonly parameters: Readonly<Record<string, unknown>>;
};

export type ToolCall = { readonly id: string; readonly name: string; readonly arguments: unknown };

export type ChatMessage =
  | { readonly role: "system"; readonly content: string }
  | { readonly role: "user"; readonly content: string }
  | { readonly role: "assistant"; readonly content: string; readonly toolCalls: ToolCall[] }
  | {
      readonly role: "tool";
      readonly toolCallId: string;
      readonly name: string;
      readonly content: string;
    };

export type CompletionRequest = {
  readonly prompt: PromptRef;
  readonly messages: readonly ChatMessage[];
  readonly tools: readonly ToolSpec[];
  readonly maxOutputTokens: number;
};

/** Either the model asks for tools, or it answers the member. */
export type ModelTurn =
  | { readonly kind: "tool_calls"; readonly message: ChatMessage; readonly calls: ToolCall[] }
  | { readonly kind: "answer"; readonly reply: string };

export interface LanguageModel {
  /** Throws an UpstreamError when the model is unavailable or its answer is invalid. */
  complete(request: CompletionRequest): Promise<ModelTurn>;
}

/** A versioned prompt, injected by the composition root. */
export type AssistantPrompt = PromptRef & {
  readonly system: string;
  render(input: { associationName: string; today: string; request: string }): string;
};
