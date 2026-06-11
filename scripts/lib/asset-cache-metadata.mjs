import {existsSync, readFileSync, renameSync, rmSync, writeFileSync} from "node:fs";
import {createHash, randomUUID} from "node:crypto";

const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");
export const cacheMetadataPath = (cachePath) => `${cachePath}.metadata.json`;

const removeIfExists = (filePath) => {
  if (existsSync(filePath)) rmSync(filePath);
};

export const removeCacheEntry = (cachePath) => {
  removeIfExists(cachePath);
  removeIfExists(cacheMetadataPath(cachePath));
};

export const inspectCacheEntry = ({cachePath, bytes, now = new Date()}) => {
  const metadataPath = cacheMetadataPath(cachePath);
  if (!existsSync(metadataPath)) return {status: "invalid", reason: "cache metadata missing"};
  try {
    const metadata = JSON.parse(readFileSync(metadataPath, "utf-8"));
    if (metadata.checksum_sha256 !== sha256(bytes)) {
      return {status: "invalid", reason: "cache checksum mismatch"};
    }
    if (metadata.vision_status !== "approved") {
      return {status: "invalid", reason: "cache Vision approval missing"};
    }
    const expiresAt = Date.parse(metadata.approval_expires_at);
    if (!Number.isFinite(expiresAt)) return {status: "invalid", reason: "cache approval expiry invalid"};
    return expiresAt <= now.getTime()
      ? {status: "expired", metadata}
      : {status: "valid", metadata};
  } catch {
    return {status: "invalid", reason: "cache metadata unreadable"};
  }
};

export const writeApprovedCacheEntry = ({
  cachePath,
  bytes,
  visionModel,
  approvalDays = 7,
  now = new Date(),
}) => {
  const metadataPath = cacheMetadataPath(cachePath);
  const tempSuffix = `${process.pid}.${Date.now()}.${randomUUID()}.tmp`;
  const imageTemp = `${cachePath}.${tempSuffix}`;
  const metadataTemp = `${metadataPath}.${tempSuffix}`;
  const expiresAt = new Date(now.getTime() + approvalDays * 24 * 60 * 60 * 1000);
  const metadata = {
    checksum_sha256: sha256(bytes),
    vision_status: "approved",
    vision_model: visionModel || "unknown",
    reviewed_at: now.toISOString(),
    approval_expires_at: expiresAt.toISOString(),
  };
  writeFileSync(imageTemp, bytes);
  writeFileSync(metadataTemp, `${JSON.stringify(metadata, null, 2)}\n`, "utf-8");
  renameSync(imageTemp, cachePath);
  renameSync(metadataTemp, metadataPath);
  return metadata;
};
