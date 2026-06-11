const RETRYABLE_STATUS_CODES = new Set([408, 429, 500, 502, 503, 504]);
const RETRYABLE_ERROR_CODES = new Set([
  "ECONNRESET",
  "ECONNREFUSED",
  "ETIMEDOUT",
  "UND_ERR_CONNECT_TIMEOUT",
]);

export const isRetryableLlmError = (error) => {
  if (!error) return false;
  if (error.retryable === true || error.name === "SyntaxError" || error.name === "SchemaValidationError") {
    return true;
  }
  if (RETRYABLE_STATUS_CODES.has(Number(error.status))) return true;
  if (RETRYABLE_ERROR_CODES.has(error.code)) return true;
  return error.name === "TimeoutError" || error.name === "AbortError";
};

export const withLlmRetries = async (
  operation,
  {maxRetries = 2, onAttemptFailure = null} = {},
) => {
  let lastError;
  let previousValidationErrors = [];
  for (let attempt = 0; attempt <= maxRetries; attempt += 1) {
    try {
      return await operation({attempt, previousValidationErrors});
    } catch (error) {
      lastError = error;
      previousValidationErrors = Array.isArray(error.validationErrors)
        ? error.validationErrors
        : [error instanceof Error ? error.message : String(error)];
      if (onAttemptFailure) {
        await onAttemptFailure({attempt, error, previousValidationErrors});
      }
      if (!isRetryableLlmError(error) || attempt === maxRetries) break;
    }
  }
  throw lastError;
};
