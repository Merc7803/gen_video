import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_INPUT_PATH = "data/script-drafts/latest.json";
const DEFAULT_OUTPUT_PATH = "data/scene-plans/latest.json";
const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const DEFAULT_MODEL = "gpt-4o-mini";
const HOOK_DURATION_SEC = 5;
const OUTRO_DURATION_SEC = 5;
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
  const normalized = values.map((item) => cleanText(item, 120)).filter(Boolean).slice(0, 4);
  return normalized.length > 0 ? normalized : [fallback];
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
  return Number.isFinite(targetDurationSec) && targetDurationSec >= 30 ? targetDurationSec : 60;
};

const toHookScene = (scriptDraft, suggestion) => ({
  scene_id: "scene_1",
  section_id: "hook",
  start_sec: 0,
  end_sec: HOOK_DURATION_SEC,
  visual_type: "hook_card",
  on_screen_text: toTextArray(suggestion?.on_screen_text, "Bản tin AI giọng nói"),
  subtitle_text: trimText(suggestion?.subtitle_text, trimText(scriptDraft.hook, "Ba tin AI giọng nói đáng chú ý hôm nay.", 500), 500),
  subtitle_mode: "burned_in",
  asset_refs: Array.isArray(suggestion?.asset_refs) ? suggestion.asset_refs.map((item) => cleanText(item, 300)).filter(Boolean) : [],
  claims_ref: [],
  source_card: null,
});

const toFactualScene = (section, suggestion, index, startSec, endSec) => {
  const citation = firstCitationFor(section);

  return {
    scene_id: `scene_${index + 2}`,
    section_id: trimText(section.section_id, `section_${index + 1}`, 120),
    start_sec: startSec,
    end_sec: endSec,
    visual_type: "article_source_card",
    on_screen_text: toTextArray(suggestion?.on_screen_text, trimText(section.headline, `Tin AI ${index + 1}`, 120)),
    subtitle_text: trimText(section.narration, `Tin AI ${index + 1}.`, 500),
    subtitle_mode: "burned_in",
    asset_refs: Array.isArray(suggestion?.asset_refs) ? suggestion.asset_refs.map((item) => cleanText(item, 300)).filter(Boolean) : [],
    claims_ref: normalizeClaimsRef(section),
    source_card: toSourceCard(citation),
  };
};

const toOutroScene = (scriptDraft, suggestion, sceneNumber, startSec, endSec) => ({
  scene_id: `scene_${sceneNumber}`,
  section_id: "outro",
  start_sec: startSec,
  end_sec: endSec,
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
  if (!Array.isArray(scenePlan.scenes) || scenePlan.scenes.length === 0 || scenePlan.scenes.length > 12) {
    errors.push("ScenePlan must contain between 1 and 12 scenes");
  }

  for (const scene of scenePlan.scenes || []) {
    if (scene.end_sec <= scene.start_sec) {
      errors.push(`Scene ${scene.scene_id} end_sec must be greater than start_sec`);
    }
    if (!Array.isArray(scene.on_screen_text) || scene.on_screen_text.length === 0) {
      errors.push(`Scene ${scene.scene_id} must have on_screen_text`);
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
  if (policy.sections.length + 2 > 12) {
    throw new Error("ScenePlan would exceed the 12 scene MVP limit");
  }

  const targetDurationSec = safeTargetDuration(scriptDraft);
  const factualDurationSec = (targetDurationSec - HOOK_DURATION_SEC - OUTRO_DURATION_SEC) / policy.sections.length;
  const hookSuggestion = findSuggestion(suggestions, "hook") || suggestions.find((scene) => scene?.visual_type === "hook_card");
  const outroSuggestion = findSuggestion(suggestions, "outro") || suggestions.find((scene) => scene?.visual_type === "outro_card");
  const scenes = [toHookScene(scriptDraft, hookSuggestion)];

  policy.sections.forEach((section, index) => {
    const startSec = HOOK_DURATION_SEC + factualDurationSec * index;
    const endSec = startSec + factualDurationSec;
    const suggestion = findSuggestion(suggestions, section.section_id);
    scenes.push(toFactualScene(section, suggestion, index, startSec, endSec));
  });

  scenes.push(toOutroScene(scriptDraft, outroSuggestion, scenes.length + 1, targetDurationSec - OUTRO_DURATION_SEC, targetDurationSec));

  const scenePlan = {
    schema_version: "1",
    scene_plan_id: "scene_plan_mvp_v2_latest",
    script_id: trimText(scriptDraft.script_id, "script_mvp_v2_latest", 120),
    video_format: VIDEO_FORMAT,
    scenes,
  };

  validateScenePlanContract(scenePlan);
  return scenePlan;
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

  return parseOpenAIResponseJson(await response.json());
};

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const scriptDraft = readJson(options.inputPath);
  const llmValue = options.responseFile ? readJson(options.responseFile) : await callOpenAI({model: options.model, scriptDraft});
  const scenePlan = buildScenePlan(scriptDraft, llmValue);
  const outputPath = path.resolve(options.outputPath);

  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(scenePlan, null, 2)}\n`, "utf-8");
  console.log(`Generated LLM ScenePlan with ${scenePlan.scenes.length} scene(s): ${options.outputPath}`);
};

try {
  await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
