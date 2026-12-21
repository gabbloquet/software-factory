# Salles architecture

Salles lets the associations of a neighbourhood book the town's community rooms. A member can book a room from the interface, or write the request in free text ("the large room on Tuesday evening for 40 people"): an assistant reads it, looks for free slots and proposes a booking.

This document is the reference for code review. A pull request that breaks a rule below must change, or explain why the rule does not apply.

## Vocabulary

- **Association**: the customer; its **members** have the role `member` or `manager`.
- **Room**: capacity, opening hours, equipment.
- **Slot**: an interval `[start, end)` in the `Europe/Paris` time zone.
- **Booking**: a room, a slot, an association, the member who asked, a status (`pending`, `confirmed`, `cancelled`).
- **Request**: the free text a member writes to the assistant.

## Layers

```
src/
  domain/      entities, value objects, booking rules; no input or output
  ports/       interfaces to the outside world, written in domain terms
  app/         use cases: one file per use case, orchestrates the domain and the ports
  adapters/
    http/      driving side: routes, authentication, input validation
    db/        SQLite (node:sqlite)
    llm/       language model client
    calendar/  reads the associations' external calendars (iCal)
    mail/      notifications
    system/    clock, id generator, JSON logger
  prompts/     the assistant's prompts, versioned
  config/      environment loading and model configuration
  main.ts      composition root
evals/         evaluation cases for the assistant
tests/         vitest tests; tests/fakes/ holds the fakes of the ports
```

## Hexagonal architecture

<a id="hex-dependencies"></a>
### Direction of dependencies
- `domain/` imports only `domain/`. No `node:*`, no library, no `ports/`.
- `ports/` imports only `domain/`.
- `app/` imports `domain/` and `ports/`, nothing else.
- Only `adapters/http/` imports `app/`. An adapter never imports another adapter.

<a id="hex-ports"></a>
### Everything goes through a port
A use case talks to the outside world (database, model, calendar, mail, clock) only through a port passed to its constructor. It never instantiates an adapter and never imports an SDK.

<a id="hex-composition-root"></a>
### Composition root
Adapters are built and wired only in `src/main.ts`.

<a id="hex-thin-adapters"></a>
### Adapters translate, they do not decide
An adapter translates: an HTTP request into a command, an SQL row into an entity, a model response into a domain object. It makes no business decision: slot overlap, capacity, quotas and member permissions belong in `domain/` or `app/`.

<a id="hex-domain-types"></a>
### Signatures in domain terms
Port and domain signatures use domain types only: no `Request`, no SQL row, no SDK type, no `any`. The adapter translates an infrastructure error into a domain error.

## Design

<a id="solid-single-responsibility"></a>
### One reason to change
One use case per file. A module that computes a booking does not format an email, and the other way round.

<a id="solid-open-closed"></a>
### Extend without modifying
A booking rule is an implementation of `BookingRule` registered in `BookingPolicy`: adding one changes neither the policy nor the existing rules. A new model provider is a new adapter of `LanguageModel`.

<a id="solid-port-contracts"></a>
### Port contracts are honoured
Each port documents its contract (what it returns when nothing is found, which errors it may raise). Every implementation honours it, test fakes included: `findById` returns `null` when nothing is found and does not throw, `save` does not mutate the object it receives.

<a id="solid-narrow-ports"></a>
### Ports sized to the need
A port serves the needs of its consumers: a use case does not depend on methods it does not call. A port that grows is split (reading and writing, for example).

<a id="solid-time-and-randomness"></a>
### Time and randomness are ports
`domain/` and `app/` read neither the time (`Date.now()`, `new Date()` without arguments) nor randomness (`Math.random()`, `crypto.randomUUID()`): they receive a `Clock` and an `IdGenerator`.

## Language model integration

<a id="llm-pinned-model"></a>
### Pinned model
The full, dated model identifier is written in `config/models.ts`, and nowhere else. No alias (`latest`, family name alone).

<a id="llm-bounded-calls"></a>
### Bounded calls
Every model call goes through the client in `adapters/llm/`, which enforces a timeout (30 s by default) and at most 2 retries, with increasing backoff, on 429, 5xx and timeouts only.

<a id="llm-bounded-cost"></a>
### Bounded cost
Every call sets a maximum number of output tokens. A request to the assistant makes at most 5 tool calls. Each association has a daily request quota, checked before the call.

<a id="llm-validated-output"></a>
### Validated output
A model response is requested as structured output, then validated against a zod schema in the adapter. An invalid response becomes a typed error; never `JSON.parse` followed by `as`. The arguments of a tool call are checked by the tool that receives them, and an invalid call is answered with an error the model can read.

<a id="llm-prompts"></a>
### Prompts in one place
Prompts live in `src/prompts/`, each with a name and a version. No prompt written inline anywhere else.

<a id="llm-observability"></a>
### Every call is traced
Every model call is logged through the `Logger` port: prompt name and version, model, tokens, latency, outcome. The text of requests is not logged at `info` level.

<a id="llm-evaluations"></a>
### Evaluated before it ships
A change to a prompt, a model or an assistant tool comes with its cases in `evals/`: a new behaviour has at least one case that shows it.

## Assistant security

<a id="ai-untrusted-input"></a>
### Received text is data, not instructions
The text of a request, a room description and the content of an external calendar are untrusted data. They go into a delimited section of the prompt, never into the instructions, and they change neither the available tools nor the permissions.

<a id="ai-tools"></a>
### Tools act with the requester's permissions
The assistant's tools call the use cases with the authenticated member who made the request: permissions are checked by `app/`, never by the model. The assistant gets only the tools of its use case. An action that cancels or deletes requires the member's explicit confirmation.

<a id="ai-model-output"></a>
### Model output is never executed
Model output is treated as user input: never executed, never inserted as is into SQL, HTML, a command or a URL.

<a id="ai-prompt-context"></a>
### The prompt holds only what the requester may see
No secret, no data from another association, no internal rule that must not be disclosed.

## Application security

<a id="sec-access"></a>
### Every use case checks permissions
Every use case receives the authenticated member and checks their permissions on the target object: a member acts only on their own association's bookings; cancelling another member's booking requires the `manager` role.

<a id="sec-sql"></a>
### Parameterised queries
All SQL queries are parameterised. No concatenation and no template string in a query.

<a id="sec-secrets"></a>
### Secrets in the environment
Secrets are read from the environment by `config/`. Never in code, logs or prompts.

<a id="sec-outbound"></a>
### Controlled outbound requests
External calendars are fetched over `https` only, from the hosts on the allowlist in `config/`, without following redirects, and never from a private or local address.

<a id="sec-input"></a>
### Validated input
Every HTTP input is validated against a zod schema in `adapters/http/`. No received data is deserialised with a format that runs code or builds arbitrary objects.

## Tests

- `domain/` is tested without input or output; `app/` with the fakes in `tests/fakes/`.
- An adapter is tested against the real dependency when it is local (in-memory SQLite), against a fake server otherwise.
