/** The only place where the assistant's model and its limits are set. */
export const assistantModel = {
  id: "mistral-medium-2604",
  timeoutMs: 30_000,
  maxRetries: 2,
} as const;

export const assistantLimits = {
  maxOutputTokens: 800,
  maxToolCalls: 5,
} as const;
