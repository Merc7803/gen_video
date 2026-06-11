import {existsSync, readFileSync} from "node:fs";
import path from "node:path";
import {
  fetchWithTimeout,
  parsePositiveInteger,
  parseTimeoutMs,
  readResponseJsonWithLimit,
  readResponseTextWithLimit,
} from "./fetch-with-timeout.mjs";

const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";

const retryableSchemaError = (message) => {
  const error = new Error(message);
  error.retryable = true;
  error.code = "invalid_vision_review";
  return error;
};

const validateReviewPayload = (payload) => {
  if (!payload || typeof payload !== "object") {
    throw retryableSchemaError("Vision reviewer response must be a JSON object");
  }
  if (!["approved", "rejected"].includes(payload.decision)) {
    throw retryableSchemaError("Vision reviewer decision must be approved or rejected");
  }
  if (!Array.isArray(payload.flags)) {
    throw retryableSchemaError("Vision reviewer flags must be an array");
  }
  if (typeof payload.reason !== "string" || payload.reason.trim().length === 0) {
    throw retryableSchemaError("Vision reviewer reason must be a non-empty string");
  }
  return payload;
};

const normalizeReview = (payload) => ({
  status: payload.decision === "approved" ? "approved" : "rejected",
  attempts: 1,
  flags: Array.isArray(payload.flags) ? payload.flags.map(String).slice(0, 20) : [],
  reason: String(payload.reason || "Vision reviewer returned no reason.").slice(0, 500),
});

export class FixtureVisionSafetyReviewer {
  constructor({responseDir = null} = {}) {
    this.responseDir = responseDir;
    this.name = "fixture";
    this.model = "fixture-vision-model";
  }

  async review({sceneId, attempt, reviewAttempt = attempt}) {
    if (!this.responseDir) {
      return {status: "approved", attempts: 1, flags: [], reason: "Fixture image auto-approved."};
    }
    const attemptPath = path.resolve(this.responseDir, `${sceneId}-attempt-${reviewAttempt}.json`);
    const responsePath = existsSync(attemptPath)
      ? attemptPath
      : path.resolve(this.responseDir, `${sceneId}.json`);
    const payload = JSON.parse(readFileSync(responsePath, "utf-8"));
    if (payload.error) {
      const error = new Error(String(payload.error));
      error.retryable = payload.retryable !== false;
      throw error;
    }
    return normalizeReview(validateReviewPayload(payload));
  }
}

export class OpenAIVisionSafetyReviewer {
  constructor({model, timeoutMs, responseLimitBytes} = {}) {
    this.name = "openai";
    this.model = model || process.env.ASSET_VISION_MODEL || "gpt-4o-mini";
    this.timeoutMs = parseTimeoutMs(
      timeoutMs ?? process.env.ASSET_VISION_TIMEOUT_MS,
      60000,
      "Vision review",
    );
    this.responseLimitBytes = parsePositiveInteger(
      responseLimitBytes ?? process.env.ASSET_VISION_RESPONSE_LIMIT_BYTES,
      1024 * 1024,
      "Vision response limit",
    );
  }

  async review({bytes, format, visualIntent}) {
    const apiKey = process.env.OPENAI_API_KEY;
    if (!apiKey) {
      const error = new Error("OPENAI_API_KEY is required for OpenAIVisionSafetyReviewer");
      error.retryable = false;
      throw error;
    }
    const response = await fetchWithTimeout(OPENAI_RESPONSES_URL, {
      method: "POST",
      headers: {Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json"},
      body: JSON.stringify({
        model: this.model,
        text: {
          format: {
            type: "json_schema",
            name: "vision_safety_review",
            strict: true,
            schema: {
              type: "object",
              properties: {
                decision: {enum: ["approved", "rejected"]},
                flags: {
                  type: "array",
                  items: {type: "string"},
                },
                reason: {type: "string", minLength: 1},
              },
              required: ["decision", "flags", "reason"],
              additionalProperties: false,
            },
          },
        },
        input: [{
          role: "user",
          content: [
            {
              type: "input_text",
              text: [
                "Review this generated editorial visual. Reject it if it contains recognizable people,",
                "logos/trademarks, readable text, unsafe content, or looks like documentary evidence.",
                `Intended visual: ${String(visualIntent || "").slice(0, 500)}`,
                'Return JSON only: {"decision":"approved|rejected","flags":[],"reason":"..."}.',
              ].join(" "),
            },
            {type: "input_image", image_url: `data:image/${format};base64,${bytes.toString("base64")}`},
          ],
        }],
      }),
    }, {timeoutMs: this.timeoutMs, operation: "OpenAI Vision review"});
    if (!response.ok) {
      const body = await readResponseTextWithLimit(response, {
        limitBytes: 64 * 1024,
        operation: "OpenAI Vision error response",
      });
      const error = new Error(`OpenAI vision review failed: ${response.status} ${body}`);
      error.retryable = response.status === 429 || response.status >= 500;
      throw error;
    }
    const payload = await readResponseJsonWithLimit(response, {
      limitBytes: this.responseLimitBytes,
      operation: "OpenAI Vision response",
    });
    const text = payload.output_text
      || payload.output?.flatMap((item) => item.content || []).find((item) => item.text)?.text;
    if (!text) {
      const error = new Error("OpenAI vision review returned no JSON output");
      error.retryable = true;
      throw error;
    }
    try {
      return normalizeReview(validateReviewPayload(JSON.parse(text.replace(/^```json\s*|\s*```$/g, ""))));
    } catch (error) {
      if (error instanceof SyntaxError) {
        throw retryableSchemaError(`Vision reviewer returned malformed JSON: ${error.message}`);
      }
      throw error;
    }
  }
}

export const createVisionSafetyReviewer = ({
  visionProvider,
  visionResponseDir,
  visionModel,
  visionTimeoutMs,
  visionResponseLimitBytes,
  provider,
}) => {
  const selected = visionProvider || (provider === "fixture" ? "fixture" : "openai");
  if (selected === "fixture") return new FixtureVisionSafetyReviewer({responseDir: visionResponseDir});
  if (selected === "openai") {
    return new OpenAIVisionSafetyReviewer({
      model: visionModel,
      timeoutMs: visionTimeoutMs,
      responseLimitBytes: visionResponseLimitBytes,
    });
  }
  throw new Error(`Unsupported Vision review provider: ${selected}`);
};
