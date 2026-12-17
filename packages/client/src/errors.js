export class AITableError extends Error {
  constructor({ code = 'unknown_error', message = 'AITable request failed', retryable = false, status, requestId, details, cause } = {}) {
    super(message, cause === undefined ? undefined : { cause });
    this.name = 'AITableError';
    this.code = code;
    this.retryable = Boolean(retryable);
    this.status = status;
    this.requestId = requestId;
    this.details = details;
  }
}
