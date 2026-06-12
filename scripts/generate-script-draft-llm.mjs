import {spawnSync} from "node:child_process";
import {existsSync, mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import "./lib/load-env.mjs";
import {assertGroundingReport, validateStoryBriefSchema} from "./lib/grounding-validation.mjs";
import {recordLlmRunManifest, writeLlmRunArtifact} from "./lib/llm-run-store.mjs";
import {
  fetchWithTimeout,
  parsePositiveInteger,
  parseTimeoutMs,
  readResponseJsonWithLimit,
} from "./lib/fetch-with-timeout.mjs";
import {withLlmRetries} from "./lib/llm-retry-policy.mjs";

const DEFAULT_INPUT_PATH = "data/ranked-stories/latest.json";
const DEFAULT_OUTPUT_PATH = "data/script-drafts/latest.json";
const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const DEFAULT_MODEL = "gpt-4o-mini";
const SCRIPT_WRITER_TIMEOUT_MS = parseTimeoutMs(
  process.env.SCRIPT_WRITER_TIMEOUT_MS,
  120000,
  "Script Writer",
);
const SCRIPT_WRITER_RESPONSE_LIMIT_BYTES = parsePositiveInteger(
  process.env.SCRIPT_WRITER_RESPONSE_LIMIT_BYTES,
  1024 * 1024,
  "Script Writer response limit",
);
const MAX_STORIES = 1;
const CONTENT_CHUNK_SIZE = 3000;
const MAX_SECTION_NARRATION_LENGTH = 160;
const LEGACY_SECTION_TYPES = ["hook", "context", "new_point", "why_it_matters", "closing"];
const MVP_V4_SECTION_TYPES = ["hook", "context", "deep_explanation", "new_point", "real_world_impact", "closing"];
const LEGACY_SCRIPT_PROFILE = {
  sectionTypes: LEGACY_SECTION_TYPES,
  defaultTargetDurationSec: 60,
  minTargetDurationSec: 60,
  maxTargetDurationSec: 90,
  minSections: 1,
  maxSections: 5,
  defaultScriptId: "script_mvp_v2_latest",
};
const MVP_V4_SCRIPT_PROFILE = {
  sectionTypes: MVP_V4_SECTION_TYPES,
  defaultTargetDurationSec: 110,
  minTargetDurationSec: 90,
  maxTargetDurationSec: 120,
  minSections: 8,
  maxSections: 22,
  defaultScriptId: "script_mvp_v4_latest",
};
const PROFESSIONAL_SCRIPT_PROFILE = {
  ...MVP_V4_SCRIPT_PROFILE,
  minSections: 15,
  defaultScriptId: "script_professional_latest",
};
const STORY_BRIEF_FACT_FIELDS = [
  "main_event",
  "context",
  "what_is_new",
  "important_details",
  "numbers",
  "entities",
  "impacts",
  "risks",
];
const SECTION_TYPE_ALIASES = new Map([
  ["hook", "hook"],
  ["opening", "hook"],
  ["intro", "hook"],
  ["context", "context"],
  ["background", "context"],
  ["boi_canh", "context"],
  ["deep", "deep_explanation"],
  ["deep_explanation", "deep_explanation"],
  ["explanation", "deep_explanation"],
  ["giai_thich", "deep_explanation"],
  ["giai_thich_chuyen_sau", "deep_explanation"],
  ["new", "new_point"],
  ["new_point", "new_point"],
  ["main_point", "new_point"],
  ["diem_moi", "new_point"],
  ["impact", "real_world_impact"],
  ["real_world_impact", "real_world_impact"],
  ["practical_impact", "real_world_impact"],
  ["tac_dong", "real_world_impact"],
  ["tac_dong_thuc_te", "real_world_impact"],
  ["why", "why_it_matters"],
  ["why_it_matters", "why_it_matters"],
  ["importance", "why_it_matters"],
  ["dang_chu_y", "why_it_matters"],
  ["closing", "closing"],
  ["ending", "closing"],
  ["conclusion", "closing"],
  ["ket", "closing"],
]);
const GENERIC_SPECIFIC_TERM_DENYLIST = new Set([
  "ai",
  "voice",
  "speech",
  "the",
  "this",
  "that",
  "agent",
  "model",
  "audio",
  "realtime",
]);

const generatedRunId = (agent) => `${agent}-${new Date().toISOString().replace(/[^0-9A-Za-z]+/g, "-").replace(/-$/g, "")}`;

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
    responseFile: null,
    model: process.env.SCRIPT_WRITER_MODEL || process.env.OPENAI_MODEL || DEFAULT_MODEL,
    llmRunRoot: "data/llm-runs",
    llmRunId: process.env.LLM_RUN_ID || null,
    llmItemId: null,
    database: null,
    storyBriefPath: null,
    groundingReportPath: "data/grounding-reports/latest.json",
    narrativeOutlinePath: null,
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
    } else if (arg === "--story-brief") {
      options.storyBriefPath = argv[index + 1];
      index += 1;
    } else if (arg === "--grounding-report") {
      options.groundingReportPath = argv[index + 1];
      index += 1;
    } else if (arg === "--narrative-outline") {
      options.narrativeOutlinePath = argv[index + 1];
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

const normalizeUrl = (value) => {
  if (typeof value !== "string") {
    return null;
  }

  const normalized = value.trim().replace(/\s+/g, "");
  try {
    const url = new URL(normalized);
    if (url.protocol !== "https:" && url.protocol !== "http:") {
      return null;
    }
    return url.toString();
  } catch {
    return null;
  }
};

const cleanText = (value, maxLength = 4000) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, maxLength) : "";

const cleanArticleContent = (value) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";

const splitByWords = (value, maxLength) => {
  const words = cleanText(value, 4000).split(/\s+/).filter(Boolean);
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

const splitNarrationSegments = (value, maxLength = MAX_SECTION_NARRATION_LENGTH) => {
  const text = cleanText(value, 4000);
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

const chunkText = (value, chunkSize = CONTENT_CHUNK_SIZE) => {
  const text = cleanArticleContent(value);
  if (!text) {
    return [];
  }

  const chunks = [];
  for (let index = 0; index < text.length; index += chunkSize) {
    chunks.push({
      chunk_id: `chunk_${chunks.length + 1}`,
      start_char: index,
      end_char: Math.min(index + chunkSize, text.length),
      text: text.slice(index, index + chunkSize),
    });
  }
  return chunks;
};

const toStoryId = (story, index) => {
  const rawId = story.article_id ?? story.story_id ?? `story_${index + 1}`;
  const normalized = String(rawId)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");

  return normalized ? `story_${normalized}`.slice(0, 120) : `story_${index + 1}`;
};

const toCitation = (value, fallback) => {
  const url = normalizeUrl(value?.url ?? fallback?.url);
  const sourceId = cleanText(value?.source_id ?? fallback?.source_id, 120);
  const title = cleanText(value?.title ?? fallback?.title, 300);
  const publishedAt = cleanText(value?.published_at ?? fallback?.published_at, 80);

  if (!url || !sourceId || !title) {
    return null;
  }

  return {
    url,
    source_id: sourceId,
    title,
    ...(publishedAt ? {published_at: publishedAt} : {}),
  };
};

const collectClaims = (story, storyId, fallbackCitation) => {
  const claims = Array.isArray(story.claims) ? story.claims : [];
  return claims
    .map((claim, index) => {
      const citations = (Array.isArray(claim.citations) ? claim.citations : [])
        .map((citation) => toCitation(citation, fallbackCitation))
        .filter(Boolean);
      const text = cleanText(claim.text, 800);

      if (!text || citations.length === 0) {
        return null;
      }

      const rawClaimId = cleanText(claim.claim_id || `claim_${index + 1}`, 80)
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "_")
        .replace(/^_+|_+$/g, "");

      return {
        claim_id: `${storyId}_${rawClaimId || `claim_${index + 1}`}`,
        text,
        citations,
      };
    })
    .filter(Boolean);
};

export const buildSourceLockedStories = (rankedStories) => {
  const stories = Array.isArray(rankedStories.stories)
    ? [...rankedStories.stories].sort((left, right) => Number(right.total_score || 0) - Number(left.total_score || 0))
    : [];
  const sourceLockedStories = [];
  const allowedCitationKeys = new Set();
  const allowedClaimIds = new Set();

  for (const story of stories) {
    if (sourceLockedStories.length >= MAX_STORIES) {
      break;
    }

    const storyId = toStoryId(story, sourceLockedStories.length);
    const fallbackCitation = toCitation(story, story);
    if (!fallbackCitation) {
      continue;
    }

    const claims = collectClaims(story, storyId, fallbackCitation);
    if (claims.length === 0) {
      continue;
    }

    for (const claim of claims) {
      allowedClaimIds.add(claim.claim_id);
      for (const citation of claim.citations) {
        allowedCitationKeys.add(citationKey(citation));
      }
    }

    sourceLockedStories.push({
      story_id: storyId,
      title: cleanText(story.title, 300),
      summary: cleanText(story.summary, 800),
      content_chunks: chunkText(story.content_text || story.summary || story.title),
      matched_evidence: Array.isArray(story.matched_evidence)
        ? story.matched_evidence.map((item) => cleanText(item, 500)).filter(Boolean)
        : [],
      url: fallbackCitation.url,
      source_id: fallbackCitation.source_id,
      published_at: cleanText(story.published_at || fallbackCitation.published_at, 80),
      citations: [fallbackCitation],
      claims,
    });
  }

  if (sourceLockedStories.length === 0) {
    throw new Error("No valid ranked stories with complete citations were found");
  }

  return {stories: sourceLockedStories, allowedCitationKeys, allowedClaimIds};
};

const storyBriefFacts = (storyBrief) =>
  STORY_BRIEF_FACT_FIELDS.flatMap((field) =>
    field === "main_event" ? [storyBrief?.[field]] : storyBrief?.[field] || [],
  ).filter(Boolean);

export const buildSourceLockedStoriesFromBrief = (storyBrief, {groundingReport, rankedStories} = {}) => {
  if (storyBrief?.validation?.status !== "valid") {
    throw new Error("StoryBrief validation status must be valid before Script Writer Agent");
  }
  validateStoryBriefSchema(storyBrief);
  if (!groundingReport || !rankedStories) {
    throw new Error("GroundingReport and ranked story input are required before Script Writer Agent");
  }
  assertGroundingReport({storyBrief, rankedStories, report: groundingReport});

  const storyId = toStoryId({article_id: storyBrief.article_id}, 0);
  const fallbackCitation = toCitation(
    {
      url: storyBrief.source_url,
      source_id: storyBrief.source_id,
      title: storyBrief.title,
      published_at: storyBrief.published_at,
    },
    storyBrief,
  );
  if (!fallbackCitation) {
    throw new Error("StoryBrief must include a valid source URL, source_id, and title");
  }

  const citationById = new Map(
    (Array.isArray(storyBrief.citations) ? storyBrief.citations : [])
      .filter((citation) => citation?.citation_id && cleanText(citation.evidence_text, 4000))
      .map((citation) => [citation.citation_id, citation]),
  );
  const claims = storyBriefFacts(storyBrief).map((fact, index) => {
    const evidence = (Array.isArray(fact.citations) ? fact.citations : [])
      .map((citationId) => citationById.get(citationId))
      .filter(Boolean);
    if (!cleanText(fact.text, 800) || evidence.length === 0) {
      throw new Error(`StoryBrief fact ${fact.fact_id || "(missing)"} must have valid citations`);
    }
    return {
      claim_id: `${storyId}_${cleanText(fact.fact_id || `fact_${index + 1}`, 80)}`,
      fact_id: cleanText(fact.fact_id || `fact_${index + 1}`, 80),
      citation_ids: evidence.map((citation) => citation.citation_id),
      text: cleanText(fact.text, 800),
      citations: [fallbackCitation],
    };
  });
  if (claims.length === 0) {
    throw new Error("StoryBrief must contain at least one cited fact");
  }

  const evidenceChunks = [...citationById.values()].map((citation, index) => ({
    chunk_id: cleanText(citation.content_chunk_id, 120) || `chunk_${index + 1}`,
    start_char: 0,
    end_char: cleanText(citation.evidence_text, 4000).length,
    text: cleanText(citation.evidence_text, 4000),
  }));
  const allowedCitationKeys = new Set([citationKey(fallbackCitation)]);
  const allowedClaimIds = new Set(claims.map((claim) => claim.claim_id));

  return {
    stories: [
      {
        story_id: storyId,
        title: cleanText(storyBrief.title, 300),
        summary: cleanText(storyBrief.main_event?.text, 800),
        content_chunks: evidenceChunks,
        matched_evidence: evidenceChunks.map((chunk) => chunk.text),
        url: fallbackCitation.url,
        source_id: fallbackCitation.source_id,
        published_at: cleanText(storyBrief.published_at, 80),
        citations: [fallbackCitation],
        claims,
      },
    ],
    allowedCitationKeys,
    allowedClaimIds,
  };
};

const buildPrompt = (profile = LEGACY_SCRIPT_PROFILE) => {
  const isProfessional = profile === PROFESSIONAL_SCRIPT_PROFILE;
  const isMvpV4 = profile === MVP_V4_SCRIPT_PROFILE || isProfessional;
  const sectionTypes = profile.sectionTypes.join(", ");
  const structureLine = isMvpV4
    ? "Structure the video in this order: hook, context, deep_explanation, new_point, real_world_impact, closing."
    : "Structure the video as exactly five narrative beats in this order: hook, context, new_point, why_it_matters, closing.";
  const durationLine = isProfessional
    ? "Set target_duration_sec between 90 and 120 seconds. First write one continuous_narration, then split it losslessly into 15 to 22 complete-idea sections."
    : isMvpV4
      ? "Set target_duration_sec between 90 and 120 seconds and create 8 to 14 source-dense narrative beats. Do not repeat claims just to reach a scene count; the Scene Planner may split beats into 15 to 22 scenes later."
    : "Create a concise MVP script for a short video.";
  const sourceLine = isMvpV4
    ? "Use StoryBrief-derived claims and the top article only; do not use outside knowledge or unsupported background."
    : "Use the article content_chunks as the main source for the video script.";
  const explanationLine = isMvpV4
    ? "Use deep_explanation to explain hard terms naturally in Vietnamese, without inventing facts."
    : "The hook should name the concrete article detail, context should explain only source-provided context, new_point should state the update, why_it_matters should explain why that sourced update matters, and closing should recap without adding new facts.";

  return [
    "You are the Script Writer Agent for a Vietnamese short news video.",
    "Create a ScriptDraft JSON object that conforms to schema_version 1.",
    "You will receive exactly one top-ranked article.",
    isProfessional
      ? "Follow the supplied NarrativeOutline beat order, central message, transitions, mandatory details, and forbidden claims."
      : "",
    sourceLine,
    "You may only use facts explicitly present in the input story.",
    "Allowed source fields are: title, summary, content_chunks, matched_evidence, url, source_id, published_at, citations, and claims.",
    "Do not add numbers, product names, timelines, conclusions, causes, or background context that are not present in the input.",
    "Every factual claim in narration must be supported by citations[] from the same input story.",
    "Use only claim IDs listed in the input claims array for claims_ref.",
    durationLine,
    structureLine,
    `Every section must include section_type with one of these exact values: ${sectionTypes}.`,
    explanationLine,
    "Split the script into short sections: one section should contain one sentence or one compact idea, ideally under 160 characters.",
    "Do not merge multiple facts into one long section.",
    "If content_chunks contain concrete details such as product names, numbers, latency, languages, dates, or named capabilities, the narration must include at least one of those concrete details instead of generic commentary.",
    "Use natural Vietnamese with tone marks and explain difficult terms in plain language when needed.",
    "Return the ScriptDraft object directly at the top level, not wrapped in script_draft or any other key.",
    isProfessional
      ? "The top-level keys must be exactly schema_version, script_id, narrative_outline_id, language, target_duration_sec, hook, continuous_narration, sections, closing, source_links, and claim_mappings."
      : "The top-level keys must be exactly schema_version, script_id, language, target_duration_sec, hook, sections, closing, source_links, and claim_mappings.",
    "Return strict JSON only. Do not include markdown.",
  ].join(" ");
};

const citationKey = (citation) => `${normalizeUrl(citation?.url) || ""}|${cleanText(citation?.source_id, 120)}`;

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

const unwrapScriptDraft = (value) => {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return value;
  }

  for (const key of ["script_draft", "scriptDraft", "draft", "ScriptDraft", "script"]) {
    if (value[key] && typeof value[key] === "object" && !Array.isArray(value[key])) {
      return value[key];
    }
  }

  return value;
};

const citationsForClaimIds = (claimIds, sourceStory) => {
  const claimById = new Map((sourceStory?.claims || []).map((claim) => [claim.claim_id, claim]));
  const citations = [];
  const seen = new Set();

  for (const claimId of claimIds) {
    const claim = claimById.get(claimId);
    for (const citation of claim?.citations || []) {
      const key = citationKey(citation);
      if (!seen.has(key)) {
        citations.push(citation);
        seen.add(key);
      }
    }
  }

  return citations;
};

const normalizeClaimsRef = (section, sourceStory) => {
  const claimsRef = Array.isArray(section.claims_ref)
    ? section.claims_ref.map((claimId) => cleanText(claimId, 120)).filter(Boolean)
    : [];

  if (claimsRef.length > 0) {
    return claimsRef;
  }

  return (sourceStory?.claims || []).map((claim) => claim.claim_id).filter(Boolean);
};

const normalizeCitationArray = (value) => {
  if (!Array.isArray(value)) {
    return [];
  }

  return value.map((citation) => toCitation(citation, citation)).filter(Boolean);
};

const normalizeSectionType = (section, index, profile = LEGACY_SCRIPT_PROFILE) => {
  const rawType = cleanText(section.section_type || section.type || section.stage || section.role, 80)
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return SECTION_TYPE_ALIASES.get(rawType) || profile.sectionTypes[index] || "context";
};

const normalizeSchemaId = (value, fallback) => {
  const normalized = cleanText(value, 120)
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "_")
    .replace(/[_-]+/g, "_")
    .replace(/^[_-]+|[_-]+$/g, "");
  return normalized || fallback;
};

const normalizeLanguage = (value) => {
  const text = cleanText(value, 40).toLowerCase();
  if (!text) return "vi";
  if (text === "vi" || text.startsWith("vi-") || text.includes("vietnamese") || text.includes("việt")) {
    return "vi";
  }
  return "vi";
};

const isMvpV4Profile = (profile) => profile.minTargetDurationSec === MVP_V4_SCRIPT_PROFILE.minTargetDurationSec;

const mvpV4SectionTypeForIndex = (index, total) => {
  if (index === 0) return "hook";
  if (index === total - 1) return "closing";
  const middleTypes = [
    "context",
    "context",
    "deep_explanation",
    "deep_explanation",
    "deep_explanation",
    "new_point",
    "new_point",
    "real_world_impact",
    "real_world_impact",
    "real_world_impact",
  ];
  const middleIndex = Math.floor(((index - 1) / Math.max(1, total - 2)) * middleTypes.length);
  return middleTypes[Math.min(middleTypes.length - 1, middleIndex)];
};

const fitSectionsToMvpV4Profile = (sections, sourceLockedStories, profile) => {
  if (!isMvpV4Profile(profile)) return sections;

  const sourceStory = sourceLockedStories[0];
  const adjustedSections = sections.slice(0, profile.maxSections);
  const claims = (sourceStory?.claims || []).filter((claim) => claim?.claim_id && cleanText(claim.text, 800));

  for (let index = 0; adjustedSections.length < profile.minSections && claims.length > 0; index += 1) {
    const claim = claims[index % claims.length];
    adjustedSections.push({
      section_id: `section_${adjustedSections.length + 1}`,
      story_id: sourceStory.story_id,
      section_type: "context",
      headline: cleanText(sourceStory.title, 160),
      narration: cleanText(`${sourceStory.title}: ${claim.text}`, 1000),
      claims_ref: [claim.claim_id],
      citations: citationsForClaimIds([claim.claim_id], sourceStory),
    });
  }

  return adjustedSections.map((section, index) => {
    const sourceForSection =
      sourceLockedStories.find((story) => story.story_id === section.story_id) || sourceStory;
    const claimsRef = normalizeClaimsRef(section, sourceForSection);
    const citations = normalizeCitationArray(section.citations);
    const sourceCitations = citationsForClaimIds(claimsRef, sourceForSection);
    return {
      ...section,
      section_id: `section_${index + 1}`,
      story_id: cleanText(section.story_id, 120) || sourceForSection?.story_id || "story_1",
      section_type: mvpV4SectionTypeForIndex(index, adjustedSections.length),
      claims_ref: claimsRef,
      citations: citations.length > 0 ? citations : sourceCitations,
    };
  });
};

const normalizeScriptDraft = (value, sourceLockedStories, profile = LEGACY_SCRIPT_PROFILE, narrativeOutline = null) => {
  const scriptDraft = unwrapScriptDraft(value);
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];
  const normalizedSections = fitSectionsToMvpV4Profile(sections.flatMap((section, index) => {
    const sourceStory = sourceLockedStories[index] || sourceLockedStories[0];
    const claimsRef = normalizeClaimsRef(section, sourceStory);
    const citations = normalizeCitationArray(section.citations);
    const sourceCitations = citationsForClaimIds(claimsRef, sourceStory);
    const baseSection = {
      section_id: cleanText(section.section_id, 120) || `section_${index + 1}`,
      story_id: cleanText(section.story_id, 120) || sourceStory?.story_id || `story_${index + 1}`,
      section_type: normalizeSectionType(section, index, profile),
      headline: cleanText(section.headline || section.title || sourceStory?.title, 160),
      narration: cleanText(section.narration || section.text || section.script || sourceStory?.claims?.[0]?.text || sourceStory?.summary, 1000),
      claims_ref: claimsRef,
      citations: citations.length > 0 ? citations : sourceCitations,
    };
    const narrationSegments = splitNarrationSegments(baseSection.narration);

    if (narrationSegments.length <= 1) {
      return [baseSection];
    }

    return narrationSegments.map((narration, segmentIndex) => ({
      ...baseSection,
      section_id: `${baseSection.section_id}_part_${segmentIndex + 1}`,
      narration,
    }));
  }), sourceLockedStories, profile);
  const sourceLinks = Array.isArray(scriptDraft.source_links)
    ? scriptDraft.source_links
        .map((sourceLink) => (typeof sourceLink === "string" ? normalizeUrl(sourceLink) : normalizeUrl(sourceLink?.url)))
        .filter(Boolean)
    : [...new Set(normalizedSections.flatMap((section) => section.citations.map((citation) => citation.url)))];
  const claimMappings = sourceLockedStories.flatMap((story) =>
    (story.claims || []).map((claim, index) => ({
      claim_id: claim.claim_id,
      fact_id: claim.fact_id || claim.claim_id,
      citation_ids:
        Array.isArray(claim.citation_ids) && claim.citation_ids.length > 0
          ? claim.citation_ids
          : [`citation_${index + 1}`],
    })),
  );

  return {
    schema_version: String(scriptDraft.schema_version || "1"),
    script_id: normalizeSchemaId(scriptDraft.script_id, profile.defaultScriptId),
    ...(narrativeOutline
      ? {narrative_outline_id: normalizeSchemaId(scriptDraft.narrative_outline_id, narrativeOutline.outline_id)}
      : {}),
    language: normalizeLanguage(scriptDraft.language),
    target_duration_sec: Number.isInteger(scriptDraft.target_duration_sec)
      ? scriptDraft.target_duration_sec
      : profile.defaultTargetDurationSec,
    hook: cleanText(scriptDraft.hook, 280) || "Ba tin AI giọng nói đáng chú ý hôm nay.",
    ...(narrativeOutline
      ? {
          continuous_narration:
            cleanArticleContent(scriptDraft.continuous_narration) ||
            normalizedSections.map((section) => section.narration).join(" "),
        }
      : {}),
    sections: normalizedSections,
    closing: cleanText(scriptDraft.closing, 280) || "Đó là những điểm chính của bản tin hôm nay.",
    source_links: [...new Set(sourceLinks)],
    claim_mappings: claimMappings,
  };
};

const normalizeComparableText = (value) =>
  cleanArticleContent(value)
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "");

const specificDetailsForStory = (story) => {
  const terms = new Set();
  const sourceText = [
    story?.title,
    story?.summary,
    ...(story?.matched_evidence || []),
    ...(story?.claims || []).map((claim) => claim.text),
    ...(story?.content_chunks || []).map((chunk) => chunk.text),
  ]
    .filter(Boolean)
    .join(" ");

  for (const match of sourceText.matchAll(/\b[A-Z][A-Za-z0-9-]{2,}\b/g)) {
    const term = match[0];
    if (!GENERIC_SPECIFIC_TERM_DENYLIST.has(term.toLowerCase())) {
      terms.add(term);
    }
  }

  for (const match of sourceText.matchAll(/\b\d+(?:\.\d+)?\s*(?:milliseconds|millisecond|ms|seconds|second|languages|language|models|model|tokens|percent|%)\b/gi)) {
    terms.add(match[0]);
  }

  return [...terms].slice(0, 20);
};

const validateSpecificDetailsUsed = (scriptDraft, sourceLockedStories, errors) => {
  const storyById = new Map(sourceLockedStories.map((story) => [story.story_id, story]));
  const fallbackStory = sourceLockedStories[0];

  for (const section of scriptDraft.sections || []) {
    const sourceStory = storyById.get(section.story_id) || fallbackStory;
    const specificDetails = specificDetailsForStory(sourceStory);
    if (specificDetails.length === 0) {
      continue;
    }

    const sectionText = normalizeComparableText(`${section.headline || ""} ${section.narration || ""}`);
    const usesSpecificDetail = specificDetails.some((term) => sectionText.includes(normalizeComparableText(term)));
    if (!usesSpecificDetail) {
      errors.push(
        `ScriptDraft section ${section.section_id || "(missing section_id)"} is too generic; include a concrete detail from content_chunks such as ${specificDetails.slice(0, 3).join(", ")}`,
      );
    }
  }
};

const callOpenAI = async ({model, sourceLockedStories, profile = LEGACY_SCRIPT_PROFILE, narrativeOutline = null}) => {
  const apiKey = process.env.OPENAI_API_KEY;
  if (!apiKey) {
    throw new Error("OPENAI_API_KEY is required for Script Writer Agent");
  }

  const response = await fetchWithTimeout(
    OPENAI_RESPONSES_URL,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        model,
        input: [
          {role: "system", content: buildPrompt(profile)},
          {role: "user", content: JSON.stringify({stories: sourceLockedStories, narrative_outline: narrativeOutline})},
        ],
        text: {format: {type: "json_object"}},
        store: false,
      }),
    },
    {timeoutMs: SCRIPT_WRITER_TIMEOUT_MS, operation: "OpenAI Script Writer request"},
  );

  if (!response.ok) {
    throw new Error(`OpenAI Script Writer request failed: ${response.status} ${await response.text()}`);
  }

  const rawResponse = await readResponseJsonWithLimit(response, {
    limitBytes: SCRIPT_WRITER_RESPONSE_LIMIT_BYTES,
    operation: "OpenAI Script Writer response",
  });
  return {rawResponse, parsedResponse: parseOpenAIResponseJson(rawResponse)};
};

const validateScriptDraft = (
  scriptDraft,
  {allowedCitationKeys, allowedClaimIds, sourceLockedStories = [], profile = LEGACY_SCRIPT_PROFILE},
) => {
  const errors = [];
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];

  if (scriptDraft.schema_version !== "1") {
    errors.push("ScriptDraft schema_version must be 1");
  }
  if (scriptDraft.language !== "vi") {
    errors.push("ScriptDraft language must be vi");
  }
  if (sections.length === 0) {
    errors.push("ScriptDraft must contain at least one section");
  }
  if (scriptDraft.target_duration_sec < profile.minTargetDurationSec || scriptDraft.target_duration_sec > profile.maxTargetDurationSec) {
    errors.push(
      `ScriptDraft target_duration_sec must be between ${profile.minTargetDurationSec} and ${profile.maxTargetDurationSec}`,
    );
  }
  if (sections.length < profile.minSections || sections.length > profile.maxSections) {
    errors.push(`ScriptDraft must contain between ${profile.minSections} and ${profile.maxSections} sections`);
  }
  const sectionTypes = sections.map((section) => section.section_type).filter(Boolean);
  if (sections.length >= profile.sectionTypes.length) {
    let cursor = 0;
    for (const expectedType of profile.sectionTypes) {
      const foundIndex = sectionTypes.indexOf(expectedType, cursor);
      if (foundIndex === -1) {
        errors.push(`ScriptDraft is missing required video beat ${expectedType}`);
      } else {
        cursor = foundIndex + 1;
      }
    }
  }

  for (const section of sections) {
    const sectionId = section.section_id || "(missing section_id)";
    const claimsRef = Array.isArray(section.claims_ref) ? section.claims_ref : [];
    const citations = Array.isArray(section.citations) ? section.citations : [];

    if (section.section_type && !profile.sectionTypes.includes(section.section_type)) {
      errors.push(`ScriptDraft section ${sectionId} has invalid section_type ${section.section_type}`);
    }
    if (claimsRef.length === 0) {
      errors.push(`ScriptDraft section ${sectionId} has no claims_ref`);
    }
    if (citations.length === 0) {
      errors.push(`ScriptDraft section ${sectionId} has no citations`);
    }

    for (const claimId of claimsRef) {
      if (!allowedClaimIds.has(claimId)) {
        errors.push(`ScriptDraft section ${sectionId} claim ${claimId} is not present in ranked story input`);
      }
    }

    for (const citation of citations) {
      if (!allowedCitationKeys.has(citationKey(citation))) {
        errors.push(`ScriptDraft section ${sectionId} citation ${citation.url || "(missing url)"} is not present in ranked story input`);
      }
    }
  }

  const sourceLinks = Array.isArray(scriptDraft.source_links) ? scriptDraft.source_links : [];
  for (const sourceLink of sourceLinks) {
    const normalized = normalizeUrl(sourceLink);
    const matchesCitation = [...allowedCitationKeys].some((key) => key.startsWith(`${normalized}|`));
    if (!matchesCitation) {
      errors.push(`ScriptDraft source link ${sourceLink} is not present in ranked story input`);
    }
  }

  validateSpecificDetailsUsed(scriptDraft, sourceLockedStories, errors);

  if (errors.length > 0) {
    throw new Error(`ScriptDraft validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
  }
};

const validationErrorsFrom = (error) => {
  const message = error instanceof Error ? error.message : String(error);
  const lines = message
    .split("\n")
    .map((line) => line.replace(/^- /, "").trim())
    .filter((line) => line && !line.endsWith("validation failed:"));
  return lines.length > 0 ? lines : [message];
};

const ensureGroundingReport = (options, initialStoryBrief, rankedStories) => {
  const readAndAssert = () => {
    if (!existsSync(path.resolve(options.groundingReportPath))) throw new Error("GroundingReport does not exist");
    const storyBrief = readJson(options.storyBriefPath);
    const report = readJson(options.groundingReportPath);
    assertGroundingReport({storyBrief, rankedStories, report});
    return {groundingReport: report, storyBrief};
  };
  try {
    return readAndAssert();
  } catch (initialError) {
    const validatorPath = fileURLToPath(new URL("./validate-story-brief-grounding-llm.mjs", import.meta.url));
    const result = spawnSync(
      process.execPath,
      [
        validatorPath,
        "--story-brief",
        options.storyBriefPath,
        "--ranked-stories",
        options.inputPath,
        "--output",
        options.groundingReportPath,
      ],
      {encoding: "utf-8", env: process.env, timeout: 180_000},
    );
    if (result.status !== 0) {
      const detail = (result.stderr || result.stdout || initialError.message).trim();
      throw new Error(`GroundingReport validation failed: ${detail || initialStoryBrief.story_brief_id}`);
    }
    return readAndAssert();
  }
};

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const narrativeOutline = options.narrativeOutlinePath ? readJson(options.narrativeOutlinePath) : null;
  const profile = narrativeOutline
    ? PROFESSIONAL_SCRIPT_PROFILE
    : options.storyBriefPath
      ? MVP_V4_SCRIPT_PROFILE
      : LEGACY_SCRIPT_PROFILE;
  let sourceLocked;
  if (options.storyBriefPath) {
    const initialStoryBrief = readJson(options.storyBriefPath);
    if (initialStoryBrief?.validation?.status !== "valid") {
      throw new Error("StoryBrief validation status must be valid before Script Writer Agent");
    }
    const rankedStories = readJson(options.inputPath);
    const {groundingReport, storyBrief} = ensureGroundingReport(options, initialStoryBrief, rankedStories);
    sourceLocked = buildSourceLockedStoriesFromBrief(storyBrief, {groundingReport, rankedStories});
  } else {
    sourceLocked = buildSourceLockedStories(readJson(options.inputPath));
  }
  const {stories, allowedCitationKeys, allowedClaimIds} = sourceLocked;
  const startedAt = performance.now();
  const llmResult = options.responseFile
    ? {rawResponse: readJson(options.responseFile), parsedResponse: readJson(options.responseFile)}
    : await withLlmRetries(() => callOpenAI({model: options.model, sourceLockedStories: stories, profile, narrativeOutline}));
  const scriptDraft = llmResult.parsedResponse;
  const shouldRecordLlmRun = Boolean(options.llmRunId) || !options.responseFile;
  const runId = options.llmRunId || generatedRunId("script-writer");

  let normalizedScriptDraft;
  try {
    normalizedScriptDraft = normalizeScriptDraft(scriptDraft, stories, profile, narrativeOutline);
    validateScriptDraft(normalizedScriptDraft, {allowedCitationKeys, allowedClaimIds, sourceLockedStories: stories, profile});
  } catch (error) {
    if (shouldRecordLlmRun) {
      const artifactPath = writeLlmRunArtifact({
        root: options.llmRunRoot,
        runId,
        agent: "script_writer",
        itemId: options.llmItemId || "script-draft",
        model: options.model,
        promptInput: {stories, narrative_outline: narrativeOutline},
        rawResponse: llmResult.rawResponse,
        normalizedOutput: normalizedScriptDraft || null,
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
      agent: "script_writer",
      itemId: options.llmItemId || normalizedScriptDraft.script_id,
      model: options.model,
      promptInput: {stories, narrative_outline: narrativeOutline},
      rawResponse: llmResult.rawResponse,
      normalizedOutput: normalizedScriptDraft,
      validation: {ok: true, errors: []},
      latencyMs: Math.max(0, Math.round(performance.now() - startedAt)),
      usage: llmResult.rawResponse.usage || {},
      costEstimateUsd: null,
    });
    recordLlmRunManifest({database: options.database, artifactPath});
  }

  const outputPath = path.resolve(options.outputPath);
  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(normalizedScriptDraft, null, 2)}\n`, "utf-8");
  console.log(`Generated LLM ScriptDraft with ${normalizedScriptDraft.sections.length} section(s): ${options.outputPath}`);
};

try {
  if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
    await main();
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
