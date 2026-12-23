import type { Member } from "../domain/association.ts";
import { NotFoundError, QuotaExceededError } from "../domain/errors.ts";
import { localTime } from "../domain/slot.ts";
import type { AssociationDirectory } from "../ports/directory.ts";
import type { AssistantPrompt, ChatMessage, LanguageModel } from "../ports/language-model.ts";
import type { Clock } from "../ports/system.ts";
import type { AssistantUsage } from "../ports/usage.ts";
import { type AssistantTools, assistantToolSpecs, type BookingProposal } from "./assistant-tools.ts";

export type AssistantReply = {
  readonly reply: string;
  readonly proposals: readonly BookingProposal[];
};

export type AssistantLimits = {
  readonly maxOutputTokens: number;
  readonly maxToolCalls: number;
};

export type AskAssistantDeps = {
  readonly model: LanguageModel;
  readonly prompt: AssistantPrompt;
  readonly tools: AssistantTools;
  readonly associations: AssociationDirectory;
  readonly usage: AssistantUsage;
  readonly clock: Clock;
  readonly limits: AssistantLimits;
};

const GAVE_UP =
  "I could not finish this request. Please search for a slot yourself, or rephrase it.";

export class AskAssistant {
  readonly #deps: AskAssistantDeps;

  constructor(deps: AskAssistantDeps) {
    this.#deps = deps;
  }

  async execute(member: Member, request: string): Promise<AssistantReply> {
    const { model, prompt, tools, associations, usage, clock, limits } = this.#deps;
    const association = await associations.findById(member.associationId);
    if (association === null) {
      throw new NotFoundError("association");
    }
    const today = localTime(clock.now()).day;
    if ((await usage.countOn(association.id, today)) >= association.dailyAssistantQuota) {
      throw new QuotaExceededError(
        `your association can ask the assistant ${association.dailyAssistantQuota} times a day`,
      );
    }
    await usage.record(association.id, today);

    const messages: ChatMessage[] = [
      { role: "system", content: prompt.system },
      { role: "user", content: prompt.render({ associationName: association.name, today, request }) },
    ];
    const proposals: BookingProposal[] = [];
    let toolCalls = 0;
    for (;;) {
      const turn = await model.complete({
        prompt: { name: prompt.name, version: prompt.version },
        messages,
        tools: assistantToolSpecs,
        maxOutputTokens: limits.maxOutputTokens,
      });
      if (turn.kind === "answer") {
        return { reply: turn.reply, proposals };
      }
      toolCalls += turn.calls.length;
      if (toolCalls > limits.maxToolCalls) {
        return { reply: GAVE_UP, proposals };
      }
      messages.push(turn.message);
      for (const call of turn.calls) {
        const result = await tools.run(member, call, proposals);
        messages.push({
          role: "tool",
          toolCallId: call.id,
          name: call.name,
          content: JSON.stringify(result),
        });
      }
    }
  }
}
