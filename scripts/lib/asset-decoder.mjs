import sharp from "sharp";

const MAX_FILE_BYTES = 20 * 1024 * 1024;
const MIN_DIMENSION = 256;

const retryableError = (message, code) => {
  const error = new Error(message);
  error.retryable = true;
  error.code = code;
  return error;
};

const estimatedBase64Bytes = (value) => {
  const clean = String(value || "").replace(/\s+/g, "");
  const padding = clean.endsWith("==") ? 2 : clean.endsWith("=") ? 1 : 0;
  return Math.floor((clean.length * 3) / 4) - padding;
};

export const decodeBase64AssetWithLimit = (value, {limitBytes = MAX_FILE_BYTES} = {}) => {
  if (estimatedBase64Bytes(value) > limitBytes) {
    throw retryableError(`base64 asset exceeds ${limitBytes} bytes`, "base64_asset_too_large");
  }
  const bytes = Buffer.from(String(value || ""), "base64");
  if (bytes.length > limitBytes) {
    throw retryableError(`base64 asset exceeds ${limitBytes} bytes`, "base64_asset_too_large");
  }
  return bytes;
};

const svgDimensions = (bytes) => {
  const text = bytes.toString("utf-8", 0, Math.min(bytes.length, 1000));
  if (!text.includes("<svg")) return null;
  const width = Number(text.match(/\bwidth="(\d+)"/)?.[1]);
  const height = Number(text.match(/\bheight="(\d+)"/)?.[1]);
  return width && height ? {format: "svg", width, height} : null;
};

const formatError = (error) => `asset decode failed: ${error instanceof Error ? error.message : String(error)}`;

export const decodeAndValidateAsset = async (bytes, expectedFormat = null) => {
  const errors = [];
  if (!Buffer.isBuffer(bytes) || bytes.length === 0) {
    return {ok: false, errors: ["asset decode failed: file is empty"], metadata: null};
  }
  if (bytes.length > MAX_FILE_BYTES) {
    return {ok: false, errors: ["file_size_limit_exceeded"], metadata: null};
  }

  let metadata = null;
  try {
    const decoded = await sharp(bytes, {failOn: "error"})
      .toBuffer({resolveWithObject: true});
    metadata = {
      format: decoded.info.format === "jpg" ? "jpeg" : decoded.info.format,
      width: decoded.info.width,
      height: decoded.info.height,
    };
  } catch (error) {
    errors.push(formatError(error));
  }

  if (metadata && expectedFormat && metadata.format !== expectedFormat) {
    errors.push(`asset format ${metadata.format} does not match expected ${expectedFormat}`);
  }
  if (metadata && (metadata.width < MIN_DIMENSION || metadata.height < MIN_DIMENSION)) {
    errors.push(`asset dimensions must be at least ${MIN_DIMENSION}px`);
  }
  return {ok: errors.length === 0, errors, metadata};
};

export const validateTrustedSvgFallback = (bytes) => {
  const errors = [];
  const metadata = Buffer.isBuffer(bytes) ? svgDimensions(bytes) : null;
  if (!metadata) errors.push("trusted SVG fallback is unreadable");
  if (metadata && (metadata.width < MIN_DIMENSION || metadata.height < MIN_DIMENSION)) {
    errors.push(`asset dimensions must be at least ${MIN_DIMENSION}px`);
  }
  return {ok: errors.length === 0, errors, metadata};
};
