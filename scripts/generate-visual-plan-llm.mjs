import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import "./lib/load-env.mjs";
import {recordLlmRunManifest, writeLlmRunArtifact} from "./lib/llm-run-store.mjs";

const DEFAULT_INPUT_PATH = "data/scene-plans/latest.json";
const DEFAULT_OUTPUT_PATH = "data/visual-plans/latest.json";
const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const DEFAULT_MODEL = "gpt-4o-mini";
const MAX_SCENES = 22;
const ASSET_TYPES = new Set([
  "article_image",
  "product_screenshot",
  "logo",
  "stock_footage",
  "chart",
  "typography",
  "motion_graphic",
]);

const generatedRunId = (agent) => `${agent}-${new Date().toISOString().replace(/[^0-9A-Za-z]+/g, "-").replace(/-$/g, "")}`;

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
    responseFile: null,
    model: process.env.VISUAL_PLANNER_MODEL || process.env.OPENAI_MODEL || DEFAULT_MODEL,
    llmRunRoot: "data/llm-runs",
    llmRunId: process.env.LLM_RUN_ID || null,
    llmItemId: null,
    database: null,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--input") {
      options.inputPath = argv[index + 1];
      index += 1;
    } else if (arg === "--output") {
      options.outputPath = argv[index + 1];
      index += 1;
    } else if (arg === "--response-file") {
      options.responseFile = argv[index + 1];
      index += 1;
    } else if (arg === "--model") {
      options.model = argv[index + 1];
      index += 1;
    } else if (arg === "--llm-run-root") {
      options.llmRunRoot = argv[index + 1];
      index += 1;
    } else if (arg === "--llm-run-id") {
      options.llmRunId = argv[index + 1];
      index += 1;
    } else if (arg === "--llm-item-id") {
      options.llmItemId = argv[index + 1];
      index += 1;
    } else if (arg === "--database") {
      options.database = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.inputPath || !options.outputPath) {
    throw new Error("Missing input or output path");
  }

  return options;
};

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const cleanText = (value, maxLength = 500) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, maxLength) : "";

const firstText = (...values) => values.map((value) => cleanText(value, 500)).find(Boolean) || "";

const unwrapVisualPlan = (value) => {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return value;
  }

  for (const key of ["visual_plan", "visualPlan", "plan", "VisualPlan"]) {
    if (value[key] && typeof value[key] === "object" && !Array.isArray(value[key])) {
      return value[key];
    }
  }

  return value;
};

const parseOpenAIResponseJson = (data) => {
  if (typeof data.output_text === "string" && data.output_text.trim()) {
    return JSON.parse(data.output_text);
  }

  for (const item of data.output || []) {
    for (const content of item.content || []) {
      if (typeof content.text === "string" && content.text.trim()) {
        return JSON.parse(content.text);
      }
    }
  }

  throw new Error("OpenAI response did not contain JSON text");
};

const buildPrompt = () =>
  [
    "You are the Visual Planner Agent for a Vietnamese 9:16 AI news short.",
    "Use the ScenePlan input only. Do not invent factual evidence or claim an asset proves something unless the scene source card supports it.",
    "For each scene, propose one explanatory visual, not decoration.",
    "Allowed asset_type values: article_image, product_screenshot, logo, stock_footage, chart, typography, motion_graphic.",
    "Prefer article images, official product screenshots, official logos, stock footage, charts, typography, or motion graphics when they help explain the scene.",
    "Include visual_intent, asset_type, search_query, source_requirements, fallback_strategy, and license_metadata for every scene.",
    "If an asset would imply direct evidence, set requires_source_confirmation true.",
    "Avoid using the same asset_type for too many consecutive scenes.",
    "Return strict JSON only, with a top-level scenes array or VisualPlan object.",
  ].join(" ");

const getSuggestedScenes = (llmValue) => {
  const visualPlan = unwrapVisualPlan(llmValue);
  if (Array.isArray(visualPlan?.scenes)) {
    return visualPlan.scenes;
  }
  if (Array.isArray(visualPlan)) {
    return visualPlan;
  }
  return [];
};

const sourceRequirementsFor = (assetType, scene, suggestion = {}) => {
  const suggested = suggestion.source_requirements && typeof suggestion.source_requirements === "object" ? suggestion.source_requirements : {};
  const hasSourceCard = Boolean(scene.source_card);
  const evidenceLike = ["article_image", "product_screenshot", "logo", "chart"].includes(assetType);
  const defaultAllowedSources =
    assetType === "stock_footage"
      ? ["stock"]
      : assetType === "typography" || assetType === "motion_graphic"
        ? ["generated_typography"]
        : hasSourceCard
          ? ["article", "official_site"]
          : ["official_site"];

  const allowedSources = Array.isArray(suggested.allowed_sources)
    ? suggested.allowed_sources
        .map((value) => cleanText(value, 80))
        .filter((value) => ["article", "official_site", "company_site", "stock", "generated_typography"].includes(value))
    : [];

  return {
    must_be_from_article:
      typeof suggested.must_be_from_article === "boolean" ? suggested.must_be_from_article : assetType === "article_image",
    allowed_sources: allowedSources.length > 0 ? [...new Set(allowedSources)] : defaultAllowedSources,
    avoid_misleading_evidence:
      typeof suggested.avoid_misleading_evidence === "boolean" ? suggested.avoid_misleading_evidence : true,
    requires_source_confirmation:
      typeof suggested.requires_source_confirmation === "boolean"
        ? suggested.requires_source_confirmation
        : evidenceLike,
  };
};

const licenseMetadataFor = (assetType, suggestion = {}) => {
  const suggested = suggestion.license_metadata && typeof suggestion.license_metadata === "object" ? suggestion.license_metadata : {};
  const generated = assetType === "typography" || assetType === "motion_graphic";
  const licenseStatus = cleanText(suggested.license_status, 80);
  const allowedLicenseStatuses = new Set([
    "unknown_until_asset_collector",
    "needs_verification",
    "generated_no_external_asset",
    "official_source_required",
  ]);

  return {
    license_status: allowedLicenseStatuses.has(licenseStatus)
      ? licenseStatus
      : generated
        ? "generated_no_external_asset"
        : "unknown_until_asset_collector",
    requires_attribution:
      typeof suggested.requires_attribution === "boolean" ? suggested.requires_attribution : !generated,
    notes:
      cleanText(suggested.notes, 500) ||
      (generated ? "No external asset required for generated visual." : "Asset Collector must verify license and attribution."),
  };
};

const fallbackStrategyFor = (assetType, suggestion = {}) =>
  firstText(
    suggestion.fallback_strategy,
    assetType === "typography" || assetType === "motion_graphic"
      ? "Use clean typography or motion graphic if no external asset is needed."
      : "Fallback to typography or motion graphic if no licensed asset is available.",
  );

const normalizeAssetType = (value, scene) => {
  const assetType = cleanText(value, 80);
  if (ASSET_TYPES.has(assetType)) {
    return assetType;
  }
  return scene.claims_ref?.length > 0 ? "motion_graphic" : "typography";
};

const searchQueryFor = (scene, suggestion = {}) =>
  firstText(
    suggestion.search_query,
    Array.isArray(scene.on_screen_text) ? scene.on_screen_text.join(" ") : "",
    scene.subtitle_text,
    scene.scene_id,
  );

const validateScenePlan = (scenePlan) => {
  if (!scenePlan || typeof scenePlan !== "object" || !Array.isArray(scenePlan.scenes) || scenePlan.scenes.length === 0) {
    throw new Error("ScenePlan must include at least one scene");
  }
  if (scenePlan.scenes.length > MAX_SCENES) {
    throw new Error(`ScenePlan must not exceed ${MAX_SCENES} scenes`);
  }
};

const validateSuggestions = (suggestions, sceneIds) => {
  const errors = [];
  for (const suggestion of suggestions) {
    const sceneId = cleanText(suggestion?.scene_id, 120);
    if (sceneId && !sceneIds.has(sceneId)) {
      errors.push(`VisualPlan scene ${sceneId} is not present in ScenePlan input`);
    }
  }

  if (errors.length > 0) {
    throw new Error(`VisualPlan validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
  }
};

const collectWarnings = (visualScenes) => {
  const warnings = [];
  let currentAssetType = null;
  let runLength = 0;

  for (const scene of visualScenes) {
    if (scene.asset_type === currentAssetType) {
      runLength += 1;
    } else {
      if (currentAssetType && runLength >= 3) {
        warnings.push(`asset type run: ${currentAssetType} repeated ${runLength} scene(s)`);
      }
      currentAssetType = scene.asset_type;
      runLength = 1;
    }
  }

  if (currentAssetType && runLength >= 3) {
    warnings.push(`asset type run: ${currentAssetType} repeated ${runLength} scene(s)`);
  }

  return warnings;
};

const normalizeVisualScene = (scene, suggestion = {}) => {
  const assetType = normalizeAssetType(suggestion.asset_type, scene);
  const warnings = [];
  const suggestedAssetType = cleanText(suggestion.asset_type, 80);
  if (suggestedAssetType && !ASSET_TYPES.has(suggestedAssetType)) {
    warnings.push(`unknown asset_type normalized from ${suggestedAssetType}`);
  }

  return {
    scene_id: cleanText(scene.scene_id, 120),
    visual_intent:
      firstText(
        suggestion.visual_intent,
        `Explain this scene visually: ${cleanText(scene.subtitle_text, 300)}`,
      ) || "Explain this scene with a simple visual.",
    asset_type: assetType,
    search_query: searchQueryFor(scene, suggestion),
    source_requirements: sourceRequirementsFor(assetType, scene, suggestion),
    fallback_strategy: fallbackStrategyFor(assetType, suggestion),
    license_metadata: licenseMetadataFor(assetType, suggestion),
    warnings,
  };
};

const buildVisualPlan = (scenePlan, llmValue) => {
  validateScenePlan(scenePlan);
  const suggestions = getSuggestedScenes(llmValue);
  const sceneIds = new Set(scenePlan.scenes.map((scene) => cleanText(scene.scene_id, 120)).filter(Boolean));
  validateSuggestions(suggestions, sceneIds);
  const suggestionBySceneId = new Map(
    suggestions.map((suggestion) => [cleanText(suggestion?.scene_id, 120), suggestion]).filter(([sceneId]) => sceneId),
  );
  const visualScenes = scenePlan.scenes.map((scene) => normalizeVisualScene(scene, suggestionBySceneId.get(cleanText(scene.scene_id, 120))));

  return {
    schema_version: "1",
    visual_plan_id: "visual_plan_mvp_v4_latest",
    scene_plan_id: cleanText(scenePlan.scene_plan_id, 120) || "scene_plan_mvp_v4_latest",
    scenes: visualScenes,
    warnings: collectWarnings(visualScenes),
  };
};

const callOpenAI = async ({model, scenePlan}) => {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) {
    throw new Error("OPENAI_API_KEY is required for Visual Planner Agent");
  }

  const response = await fetch(OPENAI_RESPONSES_URL, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${apiKey}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
      input: [
        {role: "system", content: buildPrompt()},
        {role: "user", content: JSON.stringify({scene_plan: scenePlan})},
      ],
      text: {format: {type: "json_object"}},
      store: false,
    }),
  });

  if (!response.ok) {
    throw new Error(`OpenAI Visual Planner request failed: ${response.status} ${await response.text()}`);
  }

  const rawResponse = await response.json();
  return {rawResponse, parsedResponse: parseOpenAIResponseJson(rawResponse)};
};

const validationErrorsFrom = (error) => {
  const message = error instanceof Error ? error.message : String(error);
  const lines = message
    .split("\n")
    .map((line) => line.replace(/^- /, "").trim())
    .filter((line) => line && !line.endsWith("validation failed:"));
  return lines.length > 0 ? lines : [message];
};

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const scenePlan = readJson(options.inputPath);
  const startedAt = performance.now();
  const llmResult = options.responseFile
    ? {rawResponse: readJson(options.responseFile), parsedResponse: readJson(options.responseFile)}
    : await callOpenAI({model: options.model, scenePlan});
  const runId = options.llmRunId || generatedRunId("visual-planner");
  const shouldRecordLlmRun = Boolean(options.llmRunId) || !options.responseFile;
  let visualPlan;

  try {
    visualPlan = buildVisualPlan(scenePlan, llmResult.parsedResponse);
  } catch (error) {
    if (shouldRecordLlmRun) {
      const artifactPath = writeLlmRunArtifact({
        root: options.llmRunRoot,
        runId,
        agent: "visual_planner",
        itemId: options.llmItemId || scenePlan.scene_plan_id || "visual-plan",
        model: options.model,
        promptInput: {scene_plan: scenePlan},
        rawResponse: llmResult.rawResponse,
        normalizedOutput: null,
        validation: {
          ok: false,
          errors: validationErrorsFrom(error),
          error_type: error instanceof Error ? error.name : "Error",
        },
        latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
        usage: llmResult.rawResponse.usage || {},
        costEstimateUsd: null,
      });
      recordLlmRunManifest({database: options.database, artifactPath});
    }
    throw error;
  }

  if (shouldRecordLlmRun) {
    const artifactPath = writeLlmRunArtifact({
      root: options.llmRunRoot,
      runId,
      agent: "visual_planner",
      itemId: options.llmItemId || visualPlan.visual_plan_id,
      model: options.model,
      promptInput: {scene_plan: scenePlan},
      rawResponse: llmResult.rawResponse,
      normalizedOutput: visualPlan,
      validation: {ok: true, errors: []},
      latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
      usage: llmResult.rawResponse.usage || {},
      costEstimateUsd: null,
    });
    recordLlmRunManifest({database: options.database, artifactPath});
  }

  const outputPath = path.resolve(options.outputPath);
  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(visualPlan, null, 2)}\n`, "utf-8");
  console.log(`Generated LLM VisualPlan with ${visualPlan.scenes.length} scene(s): ${options.outputPath}`);
};

try {
  await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
