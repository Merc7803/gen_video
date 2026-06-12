import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import "./lib/load-env.mjs";
import {recordLlmRunManifest, writeLlmRunArtifact} from "./lib/llm-run-store.mjs";

const DEFAULT_INPUT_PATH = "data/script-drafts/latest.json";
const DEFAULT_OUTPUT_PATH = "data/scene-plans/latest.json";
const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const DEFAULT_MODEL = "gpt-4o-mini";
const MIN_SCENE_DURATION_SEC = 4;
const MAX_SCENE_DURATION_SEC = 7;
const MIN_TARGET_SCENES = 15;
const MAX_SCENES = 22;
const MIN_TARGET_DURATION_SEC = 90;
const MAX_TARGET_DURATION_SEC = 120;
const MAX_SUBTITLE_TEXT_LENGTH = 120;
const MAX_ON_SCREEN_TEXT_ITEM_LENGTH = 60;
const MAX_ON_SCREEN_TEXT_TOTAL_LENGTH = 120;
const generatedRunId = (agent) => `${agent}-${new Date().toISOString().replace(/[^0-9A-Za-z]+/g, "-").replace(/-$/g, "")}`;
const VIDEO_FORMAT = {
  aspect_ratio: "9:16",
  width: 1080,
  height: 1920,
  fps: 30,
};

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
    responseFile: null,
    model: process.env.SCENE_PLANNER_MODEL || process.env.OPENAI_MODEL || DEFAULT_MODEL,
    llmRunRoot: "data/llm-runs",
    llmRunId: process.env.LLM_RUN_ID || null,
    llmItemId: null,
    database: null,
    previewOutputPath: null,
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
    } else if (arg === "--preview-output") {
      options.previewOutputPath = argv[index + 1];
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

const normalizeForMatch = (value) => cleanText(value, 2000).toLowerCase();

const splitByWords = (value, maxLength) => {
  const words = cleanText(value, 2000).split(/\s+/).filter(Boolean);
  const chunks = [];
  let current = "";

  for (const word of words) {
    const next = current ? `${current} ${word}` : word;
    if (next.length > maxLength && current) {
      chunks.push(current);
      current = word;
    } else {
      current = next;
    }
  }

  if (current) {
    chunks.push(current);
  }
  return chunks;
};

const splitNarrationSegments = (value, maxLength = MAX_SUBTITLE_TEXT_LENGTH) => {
  const text = cleanText(value, 2000);
  if (!text) {
    return [];
  }

  const sentences = text
    .split(/(?<=[.!?。！？])\s+/u)
    .map((sentence) => sentence.trim())
    .filter(Boolean);
  const segments = [];

  for (const sentence of sentences.length > 0 ? sentences : [text]) {
    if (/^\[[\d,\s]+\]$/.test(sentence) && segments.length > 0) {
      segments[segments.length - 1] = `${segments.at(-1)} ${sentence}`;
    } else if (sentence.length <= maxLength) {
      segments.push(sentence);
    } else {
      segments.push(...splitByWords(sentence, maxLength));
    }
  }

  return segments.length > 0 ? segments : [text];
};

const normalizeUrl = (value) => {
  if (typeof value !== "string") {
    return null;
  }

  try {
    const url = new URL(value.trim());
    return url.protocol === "https:" ? url.toString() : null;
  } catch {
    return null;
  }
};

const trimText = (value, fallback, maxLength) => {
  const text = cleanText(value, maxLength) || fallback;
  return text.slice(0, maxLength);
};

const compactText = (value, maxLength) => {
  const text = cleanText(value, 1000);
  if (text.length <= maxLength) {
    return text;
  }

  const words = text.split(/\s+/).filter(Boolean);
  let result = "";
  for (const word of words) {
    const candidate = result ? `${result} ${word}` : word;
    if (candidate.length > maxLength) {
      break;
    }
    result = candidate;
  }

  return result || text.slice(0, maxLength);
};

const unwrapScenePlan = (value) => {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return value;
  }

  for (const key of ["scene_plan", "scenePlan", "plan", "ScenePlan"]) {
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
    "You are the Scene Planner Agent for a Vietnamese 9:16 short news video.",
    "Create scene ideas from the input ScriptDraft only.",
    "Do not add factual claims, sources, numbers, timelines, or context that are not already in the ScriptDraft.",
    "Every factual scene must reference only claims_ref values from the matching ScriptDraft section.",
    "Every factual scene that uses claims_ref must use the source card implied by that section citation.",
    "Split long narration into multiple micro-scenes. Each factual scene subtitle_text must be one sentence or one compact phrase copied exactly from the matching ScriptDraft section.",
    "Aim for a 90 to 120 second video with 15 to 22 scenes. Each scene should target 4 to 7 seconds.",
    "Map each ScriptDraft narrative beat to one or more compact scenes; split dense beats into multiple micro-scenes.",
    "Avoid keeping the same visual layout for too many consecutive scenes.",
    "Keep subtitle_text under 120 characters.",
    "Keep every on_screen_text item under 60 characters and total on_screen_text per scene under 120 characters.",
    `Return between ${MIN_TARGET_SCENES} and ${MAX_SCENES} scenes including hook and outro when the ScriptDraft has enough material.`,
    "Use Vietnamese with tone marks for on_screen_text and subtitle_text.",
    "Return strict JSON only, with a top-level scenes array or a ScenePlan object.",
  ].join(" ");

const firstCitationFor = (section) => {
  const citation = Array.isArray(section.citations) ? section.citations[0] : null;
  const url = normalizeUrl(citation?.url);
  const sourceId = cleanText(citation?.source_id, 120);
  const title = cleanText(citation?.title, 300);

  if (!url || !sourceId || !title) {
    throw new Error(`Section ${section.section_id ?? "(missing section_id)"} has no complete HTTPS citation`);
  }

  return {url, source_id: sourceId, title};
};

const toSourceCard = (citation) => ({
  label: `Nguồn: ${trimText(citation.source_id, "source", 120)}`,
  url: trimText(citation.url, "", 300),
  source_id: trimText(citation.source_id, "", 120),
  title: trimText(citation.title, "", 300),
});

const normalizeClaimsRef = (section) =>
  Array.isArray(section.claims_ref)
    ? section.claims_ref.map((claimId) => cleanText(claimId, 120)).filter(Boolean)
    : [];

const toTextArray = (value, fallback) => {
  const values = Array.isArray(value) ? value : [value];
  const fallbackText = compactText(fallback, MAX_ON_SCREEN_TEXT_ITEM_LENGTH);
  const normalized = values
    .map((item) => compactText(item, MAX_ON_SCREEN_TEXT_ITEM_LENGTH))
    .filter(Boolean)
    .slice(0, 4);
  const candidates = normalized.length > 0 ? normalized : [fallbackText];
  const budgeted = [];
  let totalLength = 0;

  for (const candidate of candidates) {
    const remainingBudget = MAX_ON_SCREEN_TEXT_TOTAL_LENGTH - totalLength;
    if (remainingBudget <= 0) {
      break;
    }

    const text = candidate.length <= remainingBudget ? candidate : compactText(candidate, remainingBudget);
    if (!text) {
      continue;
    }

    budgeted.push(text);
    totalLength += text.length;
  }

  return budgeted.length > 0 ? budgeted : [fallbackText];
};

const getSuggestedScenes = (llmValue) => {
  const scenePlan = unwrapScenePlan(llmValue);
  if (Array.isArray(scenePlan?.scenes)) {
    return scenePlan.scenes;
  }
  if (Array.isArray(scenePlan)) {
    return scenePlan;
  }
  return [];
};

const findSuggestion = (suggestions, sectionId, fallbackIndex = -1) => {
  const bySectionId = suggestions.find((scene) => cleanText(scene?.section_id, 120) === sectionId);
  if (bySectionId) {
    return bySectionId;
  }

  return fallbackIndex >= 0 ? suggestions[fallbackIndex] : null;
};

const findSuggestions = (suggestions, sectionId) =>
  suggestions.filter((scene) => cleanText(scene?.section_id, 120) === sectionId);

const isSubtitleAllowedForSection = (suggestion, section) => {
  const subtitle = normalizeForMatch(suggestion?.subtitle_text);
  if (!subtitle) {
    return false;
  }

  return normalizeForMatch(section.narration).includes(subtitle);
};

const collectScriptDraftPolicy = (scriptDraft) => {
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];
  const allowedClaims = new Set();
  const sectionById = new Map();
  const citationUrlsBySection = new Map();

  for (const section of sections) {
    const sectionId = cleanText(section.section_id, 120);
    if (!sectionId) {
      continue;
    }

    sectionById.set(sectionId, section);
    citationUrlsBySection.set(
      sectionId,
      new Set((Array.isArray(section.citations) ? section.citations : []).map((citation) => normalizeUrl(citation?.url)).filter(Boolean)),
    );

    for (const claimId of Array.isArray(section.claims_ref) ? section.claims_ref : []) {
      const normalizedClaimId = cleanText(claimId, 120);
      if (normalizedClaimId) {
        allowedClaims.add(normalizedClaimId);
      }
    }
  }

  return {sections, allowedClaims, sectionById, citationUrlsBySection};
};

const validateSuggestions = (suggestions, {allowedClaims, sectionById, citationUrlsBySection}) => {
  const errors = [];

  for (const suggestion of suggestions) {
    const sectionId = cleanText(suggestion?.section_id, 120);
    const section = sectionById.get(sectionId);
    const claimsRef = Array.isArray(suggestion?.claims_ref) ? suggestion.claims_ref : [];

    for (const rawClaimId of claimsRef) {
      const claimId = cleanText(rawClaimId, 120);
      if (!allowedClaims.has(claimId)) {
        errors.push(`Scene ${sectionId || "(missing section_id)"} claim ${claimId} is not present in ScriptDraft input`);
      } else if (section && !new Set(section.claims_ref || []).has(claimId)) {
        errors.push(`Scene ${sectionId} claim ${claimId} is not cited by its ScriptDraft section`);
      }
    }

    const suggestedSourceUrl = normalizeUrl(suggestion?.source_card?.url);
    if (suggestedSourceUrl && section && !citationUrlsBySection.get(sectionId)?.has(suggestedSourceUrl)) {
      errors.push(`Scene ${sectionId} source ${suggestedSourceUrl} is not present in ScriptDraft input`);
    }
  }

  if (errors.length > 0) {
    throw new Error(`ScenePlan validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
  }
};

const safeTargetDuration = (scriptDraft) => {
  const targetDurationSec = Number(scriptDraft.target_duration_sec);
  return Number.isFinite(targetDurationSec) && targetDurationSec >= 30 ? targetDurationSec : MIN_TARGET_DURATION_SEC;
};

const sceneDurationFor = (targetDurationSec, sceneCount) =>
  Math.max(
    MIN_SCENE_DURATION_SEC,
    Math.min(MAX_SCENE_DURATION_SEC, targetDurationSec / Math.max(sceneCount, 1)),
  );

const sceneDurationTotal = (scenes) =>
  Number(
    (Array.isArray(scenes) ? scenes : []).reduce((total, scene) => total + Number(scene.end_sec - scene.start_sec || 0), 0).toFixed(3),
  );

const collectScenePlanWarnings = (scenePlan) => {
  const scenes = Array.isArray(scenePlan.scenes) ? scenePlan.scenes : [];
  const warnings = [];
  const totalDurationSec = sceneDurationTotal(scenes);

  if (scenes.length < MIN_TARGET_SCENES) {
    warnings.push(`scene count below target: ${scenes.length}/${MIN_TARGET_SCENES}`);
  }
  if (scenes.length > MAX_SCENES) {
    warnings.push(`scene count above target: ${scenes.length}/${MAX_SCENES}`);
  }
  if (totalDurationSec < MIN_TARGET_DURATION_SEC) {
    warnings.push(`duration below target: ${totalDurationSec}s/${MIN_TARGET_DURATION_SEC}s`);
  }
  if (totalDurationSec > MAX_TARGET_DURATION_SEC) {
    warnings.push(`duration above target: ${totalDurationSec}s/${MAX_TARGET_DURATION_SEC}s`);
  }

  for (const scene of scenes) {
    const durationSec = Number(scene.end_sec - scene.start_sec || 0);
    if (durationSec < MIN_SCENE_DURATION_SEC) {
      warnings.push(`scene ${scene.scene_id} duration below target: ${durationSec.toFixed(3)}s`);
    }
    if (durationSec > MAX_SCENE_DURATION_SEC) {
      warnings.push(`scene ${scene.scene_id} duration above target: ${durationSec.toFixed(3)}s`);
    }

    const subtitleLength = cleanText(scene.subtitle_text, 1000).length;
    if (subtitleLength > MAX_SUBTITLE_TEXT_LENGTH) {
      warnings.push(`scene ${scene.scene_id} subtitle length above target: ${subtitleLength}`);
    }

    const onScreenText = Array.isArray(scene.on_screen_text) ? scene.on_screen_text : [];
    const onScreenTotal = onScreenText.reduce((total, item) => total + cleanText(item, 1000).length, 0);
    if (onScreenTotal > MAX_ON_SCREEN_TEXT_TOTAL_LENGTH) {
      warnings.push(`scene ${scene.scene_id} on-screen total above target: ${onScreenTotal}`);
    }
    if (Array.isArray(scene.claims_ref) && scene.claims_ref.length > 0 && !scene.source_card) {
      warnings.push(`scene ${scene.scene_id} has factual claims but no source card`);
    }
  }

  let currentVisualType = null;
  let runLength = 0;
  for (const scene of scenes) {
    if (scene.visual_type === currentVisualType) {
      runLength += 1;
    } else {
      if (currentVisualType && runLength >= 2) {
        warnings.push(`layout run: ${currentVisualType} repeated ${runLength} scene(s)`);
      }
      currentVisualType = scene.visual_type;
      runLength = 1;
    }
  }
  if (currentVisualType && runLength >= 2) {
    warnings.push(`layout run: ${currentVisualType} repeated ${runLength} scene(s)`);
  }

  return warnings;
};

const withSequentialTiming = (scenes, targetDurationSec) => {
  const durationSec = sceneDurationFor(targetDurationSec, scenes.length);
  return scenes.map((scene, index) => {
    const startSec = durationSec * index;
    const endSec = startSec + durationSec;
    return {
      ...scene,
      start_sec: Number(startSec.toFixed(3)),
      end_sec: Number(endSec.toFixed(3)),
    };
  });
};

const toHookScene = (scriptDraft, suggestion) => ({
  scene_id: "scene_1",
  section_id: "hook",
  start_sec: 0,
  end_sec: MAX_SCENE_DURATION_SEC,
  visual_type: "hook_card",
  on_screen_text: toTextArray(suggestion?.on_screen_text, "Bản tin AI giọng nói"),
  subtitle_text: trimText(suggestion?.subtitle_text, trimText(scriptDraft.hook, "Ba tin AI giọng nói đáng chú ý hôm nay.", 500), 500),
  subtitle_mode: "burned_in",
  asset_refs: Array.isArray(suggestion?.asset_refs) ? suggestion.asset_refs.map((item) => cleanText(item, 300)).filter(Boolean) : [],
  claims_ref: [],
  source_card: null,
});

const claimsRefForScene = (section, suggestion) => {
  const sectionClaims = normalizeClaimsRef(section);
  const suggestedClaims = Array.isArray(suggestion?.claims_ref)
    ? suggestion.claims_ref.map((claimId) => cleanText(claimId, 120)).filter(Boolean)
    : [];

  return suggestedClaims.length > 0 ? suggestedClaims : sectionClaims;
};

const toFactualScene = (section, suggestion, index) => {
  const citation = firstCitationFor(section);
  const subtitle = isSubtitleAllowedForSection(suggestion, section)
    ? cleanText(suggestion.subtitle_text, 500)
    : trimText(section.narration, `Tin AI ${index + 1}.`, 500);

  return {
    scene_id: `scene_${index + 2}`,
    section_id: trimText(section.section_id, `section_${index + 1}`, 120),
    start_sec: 0,
    end_sec: MAX_SCENE_DURATION_SEC,
    visual_type: "article_source_card",
    on_screen_text: toTextArray(suggestion?.on_screen_text, trimText(section.headline, `Tin AI ${index + 1}`, 120)),
    subtitle_text: subtitle,
    subtitle_mode: "burned_in",
    asset_refs: Array.isArray(suggestion?.asset_refs) ? suggestion.asset_refs.map((item) => cleanText(item, 300)).filter(Boolean) : [],
    claims_ref: claimsRefForScene(section, suggestion),
    source_card: toSourceCard(citation),
  };
};

const toOutroScene = (scriptDraft, suggestion, sceneNumber, startSec, endSec) => ({
  scene_id: `scene_${sceneNumber}`,
  section_id: "outro",
  start_sec: 0,
  end_sec: MAX_SCENE_DURATION_SEC,
  visual_type: "outro_card",
  on_screen_text: toTextArray(suggestion?.on_screen_text, "Tóm tắt nhanh"),
  subtitle_text: trimText(suggestion?.subtitle_text, trimText(scriptDraft.closing, "Đó là những điểm chính của bản tin hôm nay.", 500), 500),
  subtitle_mode: "burned_in",
  asset_refs: Array.isArray(suggestion?.asset_refs) ? suggestion.asset_refs.map((item) => cleanText(item, 300)).filter(Boolean) : [],
  claims_ref: [],
  source_card: null,
});

const validateScenePlanContract = (scenePlan) => {
  const errors = [];

  if (scenePlan.schema_version !== "1") {
    errors.push("ScenePlan schema_version must be 1");
  }
  if (!Array.isArray(scenePlan.scenes) || scenePlan.scenes.length === 0 || scenePlan.scenes.length > MAX_SCENES) {
    errors.push(`ScenePlan must contain between 1 and ${MAX_SCENES} scenes`);
  }

  for (const scene of scenePlan.scenes || []) {
    if (scene.end_sec <= scene.start_sec) {
      errors.push(`Scene ${scene.scene_id} end_sec must be greater than start_sec`);
    }
    if (!Array.isArray(scene.on_screen_text) || scene.on_screen_text.length === 0) {
      errors.push(`Scene ${scene.scene_id} must have on_screen_text`);
    }
    if (cleanText(scene.subtitle_text, 1000).length > MAX_SUBTITLE_TEXT_LENGTH) {
      errors.push(`Scene ${scene.scene_id} subtitle_text exceeds ${MAX_SUBTITLE_TEXT_LENGTH} characters`);
    }
    const onScreenText = Array.isArray(scene.on_screen_text) ? scene.on_screen_text : [];
    const totalOnScreenLength = onScreenText.reduce((total, item) => total + cleanText(item, 1000).length, 0);
    for (const item of onScreenText) {
      if (cleanText(item, 1000).length > MAX_ON_SCREEN_TEXT_ITEM_LENGTH) {
        errors.push(`Scene ${scene.scene_id} on_screen_text item exceeds ${MAX_ON_SCREEN_TEXT_ITEM_LENGTH} characters`);
      }
    }
    if (totalOnScreenLength > MAX_ON_SCREEN_TEXT_TOTAL_LENGTH) {
      errors.push(`Scene ${scene.scene_id} on_screen_text total exceeds ${MAX_ON_SCREEN_TEXT_TOTAL_LENGTH} characters`);
    }
    if (Array.isArray(scene.claims_ref) && scene.claims_ref.length > 0 && !scene.source_card) {
      errors.push(`Scene ${scene.scene_id} uses claims_ref but has no source_card`);
    }
  }

  if (errors.length > 0) {
    throw new Error(`ScenePlan schema validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
  }
};

const buildScenePlan = (scriptDraft, llmValue) => {
  const policy = collectScriptDraftPolicy(scriptDraft);
  const suggestions = getSuggestedScenes(llmValue);
  validateSuggestions(suggestions, policy);

  if (policy.sections.length === 0) {
    throw new Error("ScriptDraft has no sections");
  }
  const targetDurationSec = safeTargetDuration(scriptDraft);
  const hookSuggestion = findSuggestion(suggestions, "hook") || suggestions.find((scene) => scene?.visual_type === "hook_card");
  const outroSuggestion = findSuggestion(suggestions, "outro") || suggestions.find((scene) => scene?.visual_type === "outro_card");
  const scenes = [toHookScene(scriptDraft, hookSuggestion)];

  let factualSceneIndex = 0;
  const maxFactualScenes = MAX_SCENES - 2;
  policy.sections.forEach((section) => {
    const sectionSuggestions = findSuggestions(suggestions, section.section_id)
      .filter((suggestion) => isSubtitleAllowedForSection(suggestion, section));
    const fallbackSuggestion = findSuggestion(suggestions, section.section_id);
    const narrationSegments = splitNarrationSegments(section.narration);
    const acceptedSuggestions =
      sectionSuggestions.length <= 1 && narrationSegments.length > sectionSuggestions.length
        ? narrationSegments.map((subtitleText) => ({
            ...fallbackSuggestion,
            section_id: section.section_id,
            subtitle_text: subtitleText,
            claims_ref: normalizeClaimsRef(section),
          }))
        : sectionSuggestions.length > 0
          ? sectionSuggestions
          : [fallbackSuggestion];

    for (const suggestion of acceptedSuggestions) {
      if (factualSceneIndex >= maxFactualScenes) {
        break;
      }
      scenes.push(toFactualScene(section, suggestion, factualSceneIndex));
      factualSceneIndex += 1;
    }
  });

  scenes.push(toOutroScene(scriptDraft, outroSuggestion, scenes.length + 1));

  const scenePlan = {
    schema_version: "1",
    scene_plan_id: "scene_plan_mvp_v4_latest",
    script_id: trimText(scriptDraft.script_id, "script_mvp_v3_latest", 120),
    video_format: VIDEO_FORMAT,
    scenes: withSequentialTiming(scenes, targetDurationSec),
  };

  validateScenePlanContract(scenePlan);
  return scenePlan;
};

const writeScenePlanPreview = (scenePlan, outputPath) => {
  if (!outputPath) {
    return;
  }

  const scenes = Array.isArray(scenePlan.scenes) ? scenePlan.scenes : [];
  const factualScenes = scenes.filter((scene) => Array.isArray(scene.claims_ref) && scene.claims_ref.length > 0);
  const factualScenesWithSourceCard = factualScenes.filter((scene) => scene.source_card);
  const totalDurationSec = sceneDurationTotal(scenes);
  const warnings = collectScenePlanWarnings(scenePlan);
  const lines = [
    "# ScenePlan Preview",
    "",
    `scene_plan_id: ${scenePlan.scene_plan_id}`,
    `script_id: ${scenePlan.script_id}`,
    `total scenes: ${scenes.length}`,
    `total duration: ${totalDurationSec}s`,
    `target scenes: ${MIN_TARGET_SCENES}-${MAX_SCENES}`,
    `target duration: ${MIN_TARGET_DURATION_SEC}-${MAX_TARGET_DURATION_SEC}s`,
    "",
    "## MVP v4 Warnings",
    "",
    ...(warnings.length > 0 ? warnings.map((warning) => `- ${warning}`) : ["- none"]),
    "",
    "## Source Card Coverage",
    "",
    `factual scenes: ${factualScenes.length}`,
    `with source card: ${factualScenesWithSourceCard.length}`,
    `missing source card: ${factualScenes.length - factualScenesWithSourceCard.length}`,
    "",
    "## Scene Budget",
    "",
    "| scene | duration | subtitle length | on-screen total | source card |",
    "| --- | ---: | ---: | ---: | --- |",
  ];

  for (const scene of scenes) {
    const duration = Number(scene.end_sec - scene.start_sec).toFixed(3);
    const subtitleLength = cleanText(scene.subtitle_text, 1000).length;
    const onScreenTotal = (scene.on_screen_text || []).reduce((total, item) => total + cleanText(item, 1000).length, 0);
    lines.push(
      `| ${scene.scene_id} | ${duration}s | ${subtitleLength} | ${onScreenTotal} | ${scene.source_card ? "yes" : "no"} |`,
    );
  }

  const resolvedOutputPath = path.resolve(outputPath);
  mkdirSync(path.dirname(resolvedOutputPath), {recursive: true});
  writeFileSync(resolvedOutputPath, `${lines.join("\n")}\n`, "utf-8");
};

const callOpenAI = async ({model, scriptDraft}) => {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) {
    throw new Error("OPENAI_API_KEY is required for Scene Planner Agent");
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
        {role: "user", content: JSON.stringify({script_draft: scriptDraft})},
      ],
      text: {format: {type: "json_object"}},
      store: false,
    }),
  });

  if (!response.ok) {
    throw new Error(`OpenAI Scene Planner request failed: ${response.status} ${await response.text()}`);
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
  const scriptDraft = readJson(options.inputPath);
  const startedAt = performance.now();
  const llmResult = options.responseFile
    ? {rawResponse: readJson(options.responseFile), parsedResponse: readJson(options.responseFile)}
    : await callOpenAI({model: options.model, scriptDraft});
  const llmValue = llmResult.parsedResponse;
  const shouldRecordLlmRun = Boolean(options.llmRunId) || !options.responseFile;
  const runId = options.llmRunId || generatedRunId("scene-planner");
  let scenePlan;
  try {
    scenePlan = buildScenePlan(scriptDraft, llmValue);
  } catch (error) {
    if (shouldRecordLlmRun) {
      const artifactPath = writeLlmRunArtifact({
        root: options.llmRunRoot,
        runId,
        agent: "scene_planner",
        itemId: options.llmItemId || scriptDraft.script_id || "scene-plan",
        model: options.model,
        promptInput: {script_draft: scriptDraft},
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
      agent: "scene_planner",
      itemId: options.llmItemId || scenePlan.scene_plan_id,
      model: options.model,
      promptInput: {script_draft: scriptDraft},
      rawResponse: llmResult.rawResponse,
      normalizedOutput: scenePlan,
      validation: {ok: true, errors: []},
      latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
      usage: llmResult.rawResponse.usage || {},
      costEstimateUsd: null,
    });
    recordLlmRunManifest({database: options.database, artifactPath});
  }
  const outputPath = path.resolve(options.outputPath);

  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(scenePlan, null, 2)}\n`, "utf-8");
  writeScenePlanPreview(scenePlan, options.previewOutputPath);
  console.log(`Generated LLM ScenePlan with ${scenePlan.scenes.length} scene(s): ${options.outputPath}`);
};

try {
  await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
