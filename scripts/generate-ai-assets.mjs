import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import {createHash} from "node:crypto";
import path from "node:path";
import {AssetBudgetController} from "./lib/asset-budget-controller.mjs";
import {
  inspectCacheEntry,
  removeCacheEntry,
  writeApprovedCacheEntry,
} from "./lib/asset-cache-metadata.mjs";
import {decodeAndValidateAsset, validateTrustedSvgFallback} from "./lib/asset-decoder.mjs";
import {resolveAssetPricing} from "./lib/asset-pricing.mjs";
import {isRetryableAssetError, retryableAssetError} from "./lib/asset-retry-policy.mjs";
import {createImageGenerationProvider} from "./lib/image-generation-provider.mjs";
import {createVisionSafetyReviewer} from "./lib/vision-safety-reviewer.mjs";

const MAX_SCENES = 22;
const MAX_CONCURRENCY = 3;
const MAX_RETRIES = 2;
const MAX_VISION_RETRIES = 2;

const parseArgs = (argv) => {
  const options = {
    inputPath: "data/visual-plans/latest.json",
    outputPath: "data/assets/latest-manifest.json",
    assetRoot: "data/assets",
    provider: process.env.ASSET_GENERATOR_PROVIDER || "openai",
    model: process.env.ASSET_GENERATOR_MODEL || null,
    responseDir: null,
    visionProvider: process.env.ASSET_VISION_PROVIDER || null,
    visionResponseDir: null,
    visionModel: process.env.ASSET_VISION_MODEL || null,
    runId: null,
    budgetUsd: Number(process.env.ASSET_GENERATOR_BUDGET_USD) || 0,
    imageEstimatedCostUsd: process.env.ASSET_IMAGE_ESTIMATED_COST_USD || null,
    visionEstimatedCostUsd: process.env.ASSET_VISION_ESTIMATED_COST_USD || null,
    imageTimeoutMs: process.env.ASSET_IMAGE_TIMEOUT_MS || null,
    visionTimeoutMs: process.env.ASSET_VISION_TIMEOUT_MS || null,
    imageResponseLimitBytes: process.env.ASSET_IMAGE_RESPONSE_LIMIT_BYTES || null,
    visionResponseLimitBytes: process.env.ASSET_VISION_RESPONSE_LIMIT_BYTES || null,
    budgetSafetyMargin: Number(process.env.ASSET_BUDGET_SAFETY_MARGIN ?? 0.2),
    cacheApprovalDays: Number(process.env.ASSET_CACHE_APPROVAL_DAYS) || 7,
    cacheRetentionDays: Number(process.env.ASSET_CACHE_RETENTION_DAYS) || 30,
  };
  for (let index = 0; index < argv.length; index += 1) {
    const key = argv[index];
    const value = argv[index + 1];
    if (key === "--input") options.inputPath = value;
    else if (key === "--output") options.outputPath = value;
    else if (key === "--asset-root") options.assetRoot = value;
    else if (key === "--provider") options.provider = value;
    else if (key === "--model") options.model = value;
    else if (key === "--response-dir") options.responseDir = value;
    else if (key === "--vision-provider") options.visionProvider = value;
    else if (key === "--vision-response-dir") options.visionResponseDir = value;
    else if (key === "--vision-model") options.visionModel = value;
    else if (key === "--image-timeout-ms") options.imageTimeoutMs = Number(value);
    else if (key === "--vision-timeout-ms") options.visionTimeoutMs = Number(value);
    else if (key === "--image-response-limit-bytes") options.imageResponseLimitBytes = Number(value);
    else if (key === "--vision-response-limit-bytes") options.visionResponseLimitBytes = Number(value);
    else if (key === "--run-id") options.runId = value;
    else if (key === "--budget-usd") options.budgetUsd = Number(value);
    else if (key === "--budget-safety-margin") options.budgetSafetyMargin = Number(value);
    else if (key === "--image-estimated-cost-usd") options.imageEstimatedCostUsd = Number(value);
    else if (key === "--vision-estimated-cost-usd") options.visionEstimatedCostUsd = Number(value);
    else if (key === "--cache-approval-days") options.cacheApprovalDays = Number(value);
    else if (key === "--cache-retention-days") options.cacheRetentionDays = Number(value);
    else throw new Error(`Unknown argument: ${key}`);
    index += 1;
  }
  return options;
};

const cleanText = (value, maxLength = 500) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, maxLength) : "";

const safeId = (value, fallback) => {
  const result = cleanText(value, 120)
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  return result || fallback;
};

const sha256 = (value) => createHash("sha256").update(value).digest("hex");

const buildSafePrompt = (scene) => [
  "Create a vertical-friendly editorial technology illustration for an AI news video.",
  `Visual intent: ${cleanText(scene.visual_intent, 700)}.`,
  `Concept keywords: ${cleanText(scene.search_query, 300)}.`,
  "Use conceptual shapes, devices, interfaces, waveforms, diagrams, and abstract environments.",
  "Do not depict real people or recognizable faces.",
  "Do not reproduce logos, trademarks, or real product interfaces.",
  "Do not make the image look like documentary evidence or a real event photograph.",
  "Do not include readable text; leave safe space for subtitles and source cards.",
].join(" ");

const buildSimplifiedRetryPrompt = (scene) => [
  "Create an abstract editorial technology illustration.",
  `Concept: ${cleanText(scene.visual_intent, 500)}.`,
  "Use only abstract shapes, waveforms, gradients, generic devices, and diagrams.",
  "Do not depict people, faces, brands, logos, products, interfaces, events, or readable text.",
  "Leave safe space for subtitles.",
].join(" ");

const escapeXml = (value) =>
  cleanText(value, 180)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

const fallbackSvg = (scene) => Buffer.from([
  '<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="1920" viewBox="0 0 1080 1920">',
  '<defs><linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">',
  '<stop offset="0" stop-color="#071225"/><stop offset="1" stop-color="#18366f"/>',
  "</linearGradient></defs>",
  '<rect width="1080" height="1920" fill="url(#bg)"/>',
  '<circle cx="810" cy="420" r="260" fill="#27b3ff" opacity="0.22"/>',
  '<path d="M120 960 C300 760 500 1160 960 830" fill="none" stroke="#75d5ff" stroke-width="28"/>',
  `<text x="90" y="1450" fill="#ffffff" font-size="58" font-family="Arial">${escapeXml(scene.visual_intent)}</text>`,
  '<text x="90" y="1560" fill="#80d9ff" font-size="36" font-family="Arial">AI-generated fallback visual</text>',
  "</svg>",
].join(""), "utf-8");

const fileExtension = (format) => (format === "jpeg" ? "jpg" : format);
const decodeManifest = (validation) => ({
  ok: validation.ok,
  format: validation.metadata?.format || "unknown",
  width: validation.metadata?.width || 0,
  height: validation.metadata?.height || 0,
  errors: validation.errors,
});
const validationManifest = (validation) => ({ok: validation.ok, errors: validation.errors});
const notRequiredVisionReview = (reason) => ({status: "not_required", attempts: 0, flags: [], reason});

const buildAssetRecord = ({
  scene,
  status,
  method,
  provider,
  model,
  prompt,
  sanitizedPrompt = prompt,
  promptHash,
  localPath,
  cachePath,
  bytes,
  validation,
  visionReview,
  budgetStatus,
  attemptHistory,
  retries,
  latencyMs,
  cost,
  warnings,
}) => ({
  asset_id: `asset-${safeId(scene.scene_id, "scene")}`,
  scene_id: safeId(scene.scene_id, "scene"),
  visual_intent: cleanText(scene.visual_intent, 500) || "Editorial technology illustration",
  status,
  generation_method: method,
  provider,
  model: model || "unknown",
  prompt,
  sanitized_prompt: sanitizedPrompt,
  prompt_hash: promptHash,
  local_path: path.resolve(localPath),
  cache_path: cachePath ? path.resolve(cachePath) : null,
  format: validation.metadata.format,
  width: validation.metadata.width,
  height: validation.metadata.height,
  aspect_ratio: validation.metadata.width / validation.metadata.height,
  size_bytes: bytes.length,
  checksum_sha256: sha256(bytes),
  created_at: new Date().toISOString(),
  retry_count: retries,
  latency_ms: latencyMs,
  estimated_cost_usd: cost,
  ai_generated: method === "ai_image" || method === "cache",
  validation: validationManifest(validation),
  decode_validation: decodeManifest(validation),
  vision_review: visionReview,
  budget_status: budgetStatus,
  attempt_history: attemptHistory,
  warnings,
});

const reviewImage = async ({reviewer, scene, bytes, format, attempt, budget, visionEstimatedCostUsd}) => {
  let lastError = null;
  for (let reviewAttempt = 0; reviewAttempt <= MAX_VISION_RETRIES; reviewAttempt += 1) {
    const reservation = budget.reserve(visionEstimatedCostUsd);
    if (!reservation) {
      return {
        status: "unavailable",
        attempts: reviewAttempt,
        flags: ["budget_exhausted"],
        reason: "Vision review skipped because the common asset budget was exhausted.",
      };
    }
    try {
      const result = await reviewer.review({
        sceneId: safeId(scene.scene_id, "scene"),
        attempt,
        reviewAttempt,
        bytes,
        format,
        visualIntent: scene.visual_intent,
      });
      budget.commit(reservation, visionEstimatedCostUsd);
      return {...result, attempts: reviewAttempt + 1};
    } catch (error) {
      budget.commit(reservation, visionEstimatedCostUsd);
      lastError = error;
      if (!isRetryableAssetError(error)) break;
    }
  }
  return {
    status: "unavailable",
    attempts: MAX_VISION_RETRIES + 1,
    flags: ["review_failed"],
    reason: `Vision review failed: ${lastError instanceof Error ? lastError.message : String(lastError)}`.slice(0, 500),
  };
};

const createFallbackAsset = ({
  scene,
  provider,
  runRoot,
  prompt,
  promptHash,
  startedAt,
  retries,
  requestCount,
  errors,
  visionReview,
  budgetStatus,
  attemptHistory,
}) => {
  const bytes = fallbackSvg(scene);
  const validation = validateTrustedSvgFallback(bytes);
  const localPath = path.join(runRoot, `${safeId(scene.scene_id, "scene")}.svg`);
  writeFileSync(localPath, bytes);
  const asset = buildAssetRecord({
    scene,
    status: validation.ok ? "fallback" : "failed",
    method: validation.ok ? "code_fallback" : "none",
    provider: provider.name,
    model: provider.model,
    prompt,
    promptHash,
    localPath,
    cachePath: null,
    bytes,
    validation,
    visionReview: visionReview || notRequiredVisionReview("Code fallback does not require Vision review."),
    budgetStatus,
    attemptHistory,
    retries,
    latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
    cost: 0,
    warnings: [`AI image generation failed: ${errors.at(-1) || "unknown error"}`],
  });
  asset.request_count = requestCount;
  asset.fallback_due_to_budget = budgetStatus === "exhausted";
  return asset;
};

const generateSceneAssetCore = async ({
  scene,
  provider,
  reviewer,
  runRoot,
  cacheRoot,
  budget,
  imageEstimatedCostUsd,
  visionEstimatedCostUsd,
  cacheApprovalDays,
}) => {
  const prompt = buildSafePrompt(scene);
  const promptHash = sha256(prompt);
  for (const format of ["png", "jpeg", "webp"]) {
    const cachePath = path.join(cacheRoot, `${promptHash}.${fileExtension(format)}`);
    if (!existsSync(cachePath)) continue;
    const bytes = readFileSync(cachePath);
    const validation = await decodeAndValidateAsset(bytes, format);
    const inspection = validation.ok
      ? inspectCacheEntry({cachePath, bytes})
      : {status: "invalid", reason: validation.errors.join("; ")};
    let cacheVisionReview = inspection.metadata
      ? {
          status: "approved",
          attempts: 0,
          flags: [],
          reason: "Cached asset has a valid Vision approval.",
        }
      : null;
    if (validation.ok && inspection.status === "expired") {
      cacheVisionReview = await reviewImage({
        reviewer,
        scene,
        bytes,
        format,
        attempt: 0,
        budget,
        visionEstimatedCostUsd,
      });
      if (cacheVisionReview.status === "approved") {
        writeApprovedCacheEntry({
          cachePath,
          bytes,
          visionModel: reviewer.model,
          approvalDays: cacheApprovalDays,
        });
      }
    }
    if (
      validation.ok
      && (inspection.status === "valid"
        || (inspection.status === "expired" && cacheVisionReview?.status === "approved"))
    ) {
      const localPath = path.join(runRoot, `${safeId(scene.scene_id, "scene")}.${fileExtension(format)}`);
      copyFileSync(cachePath, localPath);
      return buildAssetRecord({
        scene,
        status: "cached",
        method: "cache",
        provider: provider.name,
        model: provider.model,
        prompt,
        promptHash,
        localPath,
        cachePath,
        bytes,
        validation,
        visionReview: cacheVisionReview,
        budgetStatus: "not_charged",
        attemptHistory: [{attempt: 0, stage: "cache", status: "approved"}],
        retries: 0,
        latencyMs: 0,
        cost: 0,
        warnings: [],
      });
    }
    removeCacheEntry(cachePath);
  }

  const startedAt = performance.now();
  let retries = 0;
  let requestCount = 0;
  let totalCost = 0;
  let lastVisionReview = null;
  const errors = [];
  const attemptHistory = [];
  for (let attempt = 0; attempt <= MAX_RETRIES; attempt += 1) {
    const reservation = budget.reserve(imageEstimatedCostUsd);
    if (!reservation) {
      errors.push("asset budget exhausted before image generation request");
      attemptHistory.push({attempt, stage: "budget", status: "exhausted"});
      return createFallbackAsset({
        scene,
        provider,
        runRoot,
        prompt,
        promptHash,
        startedAt,
        retries,
        requestCount,
        errors,
        visionReview: lastVisionReview,
        budgetStatus: "exhausted",
        attemptHistory,
      });
    }

    requestCount += 1;
    const attemptPrompt = attempt === 0 ? prompt : buildSimplifiedRetryPrompt(scene);
    try {
      const result = await provider.generate({
        prompt: attemptPrompt,
        sceneId: safeId(scene.scene_id, "scene"),
        attempt,
      });
      const actualCost = result.estimatedCostUsd || imageEstimatedCostUsd;
      budget.commit(reservation, actualCost);
      totalCost += actualCost;
      const validation = await decodeAndValidateAsset(result.bytes, result.format);
      if (!validation.ok) throw retryableAssetError(validation.errors.join("; "));

      const visionReview = await reviewImage({
        reviewer,
        scene,
        bytes: result.bytes,
        format: validation.metadata.format,
        attempt,
        budget,
        visionEstimatedCostUsd,
      });
      lastVisionReview = visionReview;
      attemptHistory.push({attempt, stage: "vision_review", status: visionReview.status});
      if (visionReview.status !== "approved") {
        const reason = visionReview.status === "rejected"
          ? `Vision review rejected asset: ${visionReview.reason}`
          : `Vision review unavailable: ${visionReview.reason}`;
        throw retryableAssetError(reason);
      }

      const extension = fileExtension(validation.metadata.format);
      const cachePath = path.join(cacheRoot, `${promptHash}.${extension}`);
      const localPath = path.join(runRoot, `${safeId(scene.scene_id, "scene")}.${extension}`);
      writeApprovedCacheEntry({
        cachePath,
        bytes: result.bytes,
        visionModel: reviewer.model,
        approvalDays: cacheApprovalDays,
      });
      copyFileSync(cachePath, localPath);
      const asset = buildAssetRecord({
        scene,
        status: "generated",
        method: "ai_image",
        provider: provider.name,
        model: result.model || provider.model,
        prompt,
        sanitizedPrompt: attemptPrompt,
        promptHash,
        localPath,
        cachePath,
        bytes: result.bytes,
        validation,
        visionReview,
        budgetStatus: actualCost > 0 ? "charged" : "not_charged",
        attemptHistory,
        retries,
        latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
        cost: totalCost,
        warnings: [],
      });
      asset.request_count = requestCount;
      asset.fallback_due_to_budget = false;
      return asset;
    } catch (error) {
      budget.release(reservation);
      const message = error instanceof Error ? error.message : String(error);
      errors.push(message);
      attemptHistory.push({attempt, stage: "generation", status: "failed", error: message.slice(0, 500)});
      if (!isRetryableAssetError(error) || attempt === MAX_RETRIES) break;
      retries += 1;
    }
  }

  return createFallbackAsset({
    scene,
    provider,
    runRoot,
    prompt,
    promptHash,
    startedAt,
    retries,
    requestCount,
    errors,
    visionReview: lastVisionReview,
    budgetStatus: totalCost > 0 ? "charged" : "not_charged",
    attemptHistory,
  });
};

const cloneAssetForScene = ({sourceAsset, scene, runRoot}) => {
  const extension = fileExtension(sourceAsset.format);
  const localPath = path.join(runRoot, `${safeId(scene.scene_id, "scene")}.${extension}`);
  copyFileSync(sourceAsset.local_path, localPath);
  const bytes = readFileSync(localPath);
  const reusable = sourceAsset.status === "generated" || sourceAsset.status === "cached";
  const validation = {
    ok: sourceAsset.validation.ok,
    errors: sourceAsset.validation.errors,
    metadata: {
      format: sourceAsset.format,
      width: sourceAsset.width,
      height: sourceAsset.height,
    },
  };
  const asset = buildAssetRecord({
    scene,
    status: reusable ? "cached" : sourceAsset.status,
    method: reusable ? "cache" : sourceAsset.generation_method,
    provider: sourceAsset.provider,
    model: sourceAsset.model,
    prompt: sourceAsset.prompt,
    sanitizedPrompt: sourceAsset.sanitized_prompt,
    promptHash: sourceAsset.prompt_hash,
    localPath,
    cachePath: sourceAsset.cache_path,
    bytes,
    validation,
    visionReview: sourceAsset.vision_review,
    budgetStatus: reusable ? "not_charged" : sourceAsset.budget_status,
    attemptHistory: [{attempt: 0, stage: "dedupe", status: "reused"}],
    retries: 0,
    latencyMs: 0,
    cost: 0,
    warnings: [],
  });
  asset.request_count = 0;
  asset.fallback_due_to_budget = sourceAsset.budget_status === "exhausted";
  return asset;
};

const generateSceneAsset = async (options) => {
  const promptHash = sha256(buildSafePrompt(options.scene));
  if (!options.sharedPromptTasks) return generateSceneAssetCore(options);
  const existingTask = options.sharedPromptTasks.get(promptHash);
  if (existingTask) {
    return cloneAssetForScene({
      sourceAsset: await existingTask,
      scene: options.scene,
      runRoot: options.runRoot,
    });
  }
  const task = generateSceneAssetCore(options);
  options.sharedPromptTasks.set(promptHash, task);
  try {
    return await task;
  } catch (error) {
    options.sharedPromptTasks.delete(promptHash);
    throw error;
  }
};

const mapConcurrent = async (items, limit, operation) => {
  const results = new Array(items.length);
  let nextIndex = 0;
  const worker = async () => {
    while (nextIndex < items.length) {
      const index = nextIndex;
      nextIndex += 1;
      results[index] = await operation(items[index]);
    }
  };
  await Promise.all(Array.from({length: Math.min(limit, items.length)}, worker));
  return results;
};

const cleanExpiredCache = ({cacheRoot, retentionDays, activePromptHashes}) => {
  if (!Number.isFinite(retentionDays) || retentionDays < 0) {
    throw new Error("cache retention days must be a non-negative number");
  }
  const cutoff = Date.now() - retentionDays * 24 * 60 * 60 * 1000;
  let removed = 0;
  for (const entry of readdirSync(cacheRoot, {withFileTypes: true})) {
    if (!entry.isFile()) continue;
    const promptHash = entry.name.split(".", 1)[0];
    const filePath = path.join(cacheRoot, entry.name);
    if (!activePromptHashes.has(promptHash) && statSync(filePath).mtimeMs < cutoff) {
      rmSync(filePath);
      removed += 1;
    }
  }
  return removed;
};

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const visualPlan = JSON.parse(readFileSync(path.resolve(options.inputPath), "utf-8"));
  if (!Array.isArray(visualPlan.scenes) || visualPlan.scenes.length === 0 || visualPlan.scenes.length > MAX_SCENES) {
    throw new Error(`VisualPlan must contain between 1 and ${MAX_SCENES} scenes`);
  }

  const runId = safeId(
    options.runId || `asset-generator-${new Date().toISOString().replace(/[^0-9A-Za-z]+/g, "-")}`,
    "asset-run",
  );
  const assetRoot = path.resolve(options.assetRoot);
  const runRoot = path.join(assetRoot, "runs", runId);
  const cacheRoot = path.join(assetRoot, "cache");
  mkdirSync(runRoot, {recursive: true});
  mkdirSync(cacheRoot, {recursive: true});
  const activePromptHashes = new Set(visualPlan.scenes.map((scene) => sha256(buildSafePrompt(scene))));
  const removedCacheFiles = cleanExpiredCache({
    cacheRoot,
    retentionDays: options.cacheRetentionDays,
    activePromptHashes,
  });
  const provider = createImageGenerationProvider(options);
  const reviewer = createVisionSafetyReviewer(options);
  const pricing = resolveAssetPricing({
    provider: provider.name,
    imageModel: provider.model,
    visionProvider: reviewer.name,
    visionModel: reviewer.model,
    budgetUsd: options.budgetUsd,
    imageOverrideUsd: options.imageEstimatedCostUsd,
    visionOverrideUsd: options.visionEstimatedCostUsd,
  });
  const budget = new AssetBudgetController(options.budgetUsd, {safetyMargin: options.budgetSafetyMargin});
  const sharedPromptTasks = new Map();
  const assets = await mapConcurrent(visualPlan.scenes, MAX_CONCURRENCY, (scene) =>
    generateSceneAsset({
      scene,
      provider,
      reviewer,
      runRoot,
      cacheRoot,
      budget,
      imageEstimatedCostUsd: pricing.imageEstimatedCostUsd,
      visionEstimatedCostUsd: pricing.visionEstimatedCostUsd,
      cacheApprovalDays: options.cacheApprovalDays,
      sharedPromptTasks,
    }));

  const count = (status) => assets.filter((asset) => asset.status === status).length;
  const warnings = assets.flatMap((asset) => asset.warnings.map((warning) => `${asset.scene_id}: ${warning}`));
  if (pricing.imagePricingSource === "unknown") {
    warnings.push(
      `image pricing is unknown for ${provider.name}/${provider.model}; estimated image cost is recorded as 0 USD`,
    );
  }
  if (pricing.visionPricingSource === "unknown") {
    warnings.push(
      `Vision pricing is unknown for ${reviewer.name}/${reviewer.model}; estimated Vision cost is recorded as 0 USD`,
    );
  }
  if (removedCacheFiles > 0) warnings.push(`cache retention removed ${removedCacheFiles} expired file(s)`);
  const estimatedCostUsd = assets.reduce((sum, asset) => sum + asset.estimated_cost_usd, 0);
  if (options.budgetUsd > 0 && estimatedCostUsd > options.budgetUsd) {
    warnings.push(
      `estimated asset generation cost ${estimatedCostUsd.toFixed(4)} USD exceeded budget ${options.budgetUsd.toFixed(4)} USD`,
    );
  }
  const manifest = {
    schema_version: "1",
    run_id: runId,
    visual_plan_id: safeId(visualPlan.visual_plan_id, "visual-plan"),
    provider: provider.name,
    summary: {
      total_scenes: assets.length,
      generated: count("generated"),
      cached: count("cached"),
      fallback: count("fallback"),
      failed: count("failed"),
      request_count: assets.reduce((sum, asset) => sum + (asset.request_count || 0), 0),
      retry_count: assets.reduce((sum, asset) => sum + asset.retry_count, 0),
      estimated_cost_usd: estimatedCostUsd,
      budget_limit_usd: options.budgetUsd,
      budget_safety_margin: options.budgetSafetyMargin,
      estimated_spent_usd: budget.spentUsd,
      fallback_due_to_budget: assets.filter((asset) => asset.fallback_due_to_budget).length,
      image_pricing_source: pricing.imagePricingSource,
      vision_pricing_source: pricing.visionPricingSource,
      warnings,
    },
    assets: assets.map(({request_count: _requestCount, fallback_due_to_budget: _fallback, ...asset}) => asset),
  };
  const outputPath = path.resolve(options.outputPath);
  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(manifest, null, 2)}\n`, "utf-8");
  console.log(
    `Generated asset manifest: scenes=${assets.length}, generated=${manifest.summary.generated}, cached=${manifest.summary.cached}, fallback=${manifest.summary.fallback}, output=${options.outputPath}`,
  );
};

try {
  await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
