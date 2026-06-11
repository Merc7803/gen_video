import {existsSync, readFileSync} from "node:fs";
import path from "node:path";
import {decodeBase64AssetWithLimit} from "./asset-decoder.mjs";
import {
  fetchWithTimeout,
  parsePositiveInteger,
  parseTimeoutMs,
  readResponseJsonWithLimit,
  readResponseTextWithLimit,
} from "./fetch-with-timeout.mjs";

const OPENAI_IMAGES_URL = "https://api.openai.com/v1/images/generations";
const MAX_IMAGE_BYTES = 20 * 1024 * 1024;

export class ImageGenerationProvider {
  async generate() {
    throw new Error("ImageGenerationProvider.generate must be implemented");
  }
}

export class FixtureImageProvider extends ImageGenerationProvider {
  constructor({responseDir}) {
    super();
    this.responseDir = responseDir;
    this.name = "fixture";
    this.model = "fixture-model";
  }

  async generate({sceneId, attempt = 0}) {
    const attemptPath = path.resolve(this.responseDir, `${sceneId}-attempt-${attempt}.json`);
    const responsePath = existsSync(attemptPath)
      ? attemptPath
      : path.resolve(this.responseDir, `${sceneId}.json`);
    const response = JSON.parse(
      readFileSync(responsePath, "utf-8"),
    );
    if (response.error) {
      const error = new Error(String(response.error));
      error.retryable = response.retryable !== false;
      throw error;
    }
    return {
      bytes: decodeBase64AssetWithLimit(response.image_base64, {limitBytes: MAX_IMAGE_BYTES}),
      format: response.format || "png",
      model: response.model || this.model,
      estimatedCostUsd: Number(response.estimated_cost_usd) || 0,
    };
  }
}

export class OpenAIImageProvider extends ImageGenerationProvider {
  constructor({model, timeoutMs, responseLimitBytes} = {}) {
    super();
    this.name = "openai";
    this.model = model || process.env.ASSET_GENERATOR_MODEL || "gpt-image-1-mini";
    this.timeoutMs = parseTimeoutMs(
      timeoutMs ?? process.env.ASSET_IMAGE_TIMEOUT_MS,
      180000,
      "image generation",
    );
    this.responseLimitBytes = parsePositiveInteger(
      responseLimitBytes ?? process.env.ASSET_IMAGE_RESPONSE_LIMIT_BYTES,
      30 * 1024 * 1024,
      "image generation response limit",
    );
  }

  async generate({prompt}) {
    const apiKey = process.env.OPENAI_API_KEY;
    if (!apiKey) {
      throw new Error("OPENAI_API_KEY is required for OpenAIImageProvider");
    }

    const response = await fetchWithTimeout(OPENAI_IMAGES_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model: this.model,
        prompt,
        size: "1024x1536",
        quality: "medium",
        output_format: "png",
        moderation: "auto",
        n: 1,
      }),
    }, {timeoutMs: this.timeoutMs, operation: "OpenAI image generation"});

    if (!response.ok) {
      const body = await readResponseTextWithLimit(response, {
        limitBytes: 64 * 1024,
        operation: "OpenAI image error response",
      });
      const error = new Error(`OpenAI image request failed: ${response.status} ${body}`);
      error.retryable = response.status === 429 || response.status >= 500;
      throw error;
    }

    const payload = await readResponseJsonWithLimit(response, {
      limitBytes: this.responseLimitBytes,
      operation: "OpenAI image response",
    });
    const imageBase64 = payload.data?.[0]?.b64_json;
    if (!imageBase64) {
      throw new Error("OpenAI image response did not contain b64_json");
    }

    return {
      bytes: decodeBase64AssetWithLimit(imageBase64, {limitBytes: MAX_IMAGE_BYTES}),
      format: "png",
      model: this.model,
      estimatedCostUsd: 0,
    };
  }
}

export const createImageGenerationProvider = ({
  provider,
  responseDir,
  model,
  imageTimeoutMs,
  imageResponseLimitBytes,
}) => {
  if (provider === "fixture") {
    if (!responseDir) throw new Error("--response-dir is required for fixture provider");
    return new FixtureImageProvider({responseDir});
  }
  if (provider === "openai") {
    return new OpenAIImageProvider({model, timeoutMs: imageTimeoutMs, responseLimitBytes: imageResponseLimitBytes});
  }
  throw new Error(`Unsupported image generation provider: ${provider}`);
};
