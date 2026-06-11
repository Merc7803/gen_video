export const parseTimeoutMs = (value, fallback, label) => {
  const timeoutMs = value === null || value === undefined || value === "" ? fallback : Number(value);
  if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) {
    throw new Error(`${label} timeout must be a positive number`);
  }
  return timeoutMs;
};

export const parsePositiveInteger = (value, fallback, label) => {
  const amount = value === null || value === undefined || value === "" ? fallback : Number(value);
  if (!Number.isInteger(amount) || amount <= 0) {
    throw new Error(`${label} must be a positive integer`);
  }
  return amount;
};

const retryableError = (message, code) => {
  const error = new Error(message);
  error.retryable = true;
  error.code = code;
  return error;
};

const headerValue = (headers, name) => {
  if (!headers) return null;
  if (typeof headers.get === "function") return headers.get(name);
  return headers[name] || headers[name.toLowerCase()] || null;
};

export const readResponseTextWithLimit = async (
  response,
  {limitBytes, operation = "response"} = {},
) => {
  const contentLength = Number(headerValue(response.headers, "content-length"));
  if (Number.isFinite(contentLength) && contentLength > limitBytes) {
    throw retryableError(`${operation} exceeded ${limitBytes} bytes`, "response_too_large");
  }

  if (!response.body || typeof response.body.getReader !== "function") {
    const text = await response.text();
    if (Buffer.byteLength(text, "utf-8") > limitBytes) {
      throw retryableError(`${operation} exceeded ${limitBytes} bytes`, "response_too_large");
    }
    return text;
  }

  const reader = response.body.getReader();
  const chunks = [];
  let totalBytes = 0;
  while (true) {
    const {done, value} = await reader.read();
    if (done) break;
    totalBytes += value.byteLength;
    if (totalBytes > limitBytes) {
      await reader.cancel();
      throw retryableError(`${operation} exceeded ${limitBytes} bytes`, "response_too_large");
    }
    chunks.push(value);
  }
  return Buffer.concat(chunks.map((chunk) => Buffer.from(chunk))).toString("utf-8");
};

export const readResponseJsonWithLimit = async (response, options) => {
  const text = await readResponseTextWithLimit(response, options);
  try {
    return JSON.parse(text);
  } catch (error) {
    throw retryableError(
      `${options?.operation || "response"} returned invalid JSON: ${error instanceof Error ? error.message : String(error)}`,
      "invalid_json",
    );
  }
};

export const fetchWithTimeout = async (
  url,
  options = {},
  {timeoutMs, fetchImpl = fetch, operation = "request"} = {},
) => {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    return await fetchImpl(url, {...options, signal: controller.signal});
  } catch (error) {
    if (controller.signal.aborted || error?.name === "AbortError") {
      throw retryableError(`${operation} timed out after ${timeoutMs}ms`, "request_timeout");
    }
    if (error instanceof TypeError) {
      throw retryableError(`${operation} failed: ${error.message}`, "network_error");
    }
    throw error;
  } finally {
    clearTimeout(timer);
  }
};
