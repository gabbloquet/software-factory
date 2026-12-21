export class DomainError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "DomainError";
    this.code = code;
  }
}

export class NotFoundError extends DomainError {
  constructor(what: string) {
    super("not_found", `${what} not found`);
  }
}

export class ForbiddenError extends DomainError {
  constructor(message: string) {
    super("forbidden", message);
  }
}

export class ConflictError extends DomainError {
  constructor(message: string) {
    super("conflict", message);
  }
}

export class InvalidRequestError extends DomainError {
  constructor(message: string) {
    super("invalid_request", message);
  }
}

export class QuotaExceededError extends DomainError {
  constructor(message: string) {
    super("quota_exceeded", message);
  }
}

/** An external service (model, calendar, mail) failed or answered something unusable. */
export class UpstreamError extends DomainError {
  constructor(service: string, message: string) {
    super("upstream_unavailable", `${service}: ${message}`);
  }
}
