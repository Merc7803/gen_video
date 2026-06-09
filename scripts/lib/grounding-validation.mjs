import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import path from "node:path";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";

const FACT_FIELDS = [
  "main_event",
  "context",
  "what_is_new",
  "important_details",
  "numbers",
  "entities",
  "impacts",
  "risks",
];

const readJson = (filePath) =>
  JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));
const storyBriefSchema = readJson("schemas/v1/story-brief.schema.json");
const groundingReportSchema = readJson(
  "schemas/v1/grounding-report.schema.json",
);
const ajv = new Ajv2020({ allErrors: true, strict: true });
addFormats(ajv);
const validateStoryBrief = ajv.compile(storyBriefSchema);
const validateGroundingReport = ajv.compile(groundingReportSchema);
const MAX_FACT_CITATION_PAIRS = 50;
const PROMPT_INJECTION_PATTERNS = [
  /ignore (all |any |the )?(previous|prior|above) instructions/i,
  /system prompt/i,
  /developer message/i,
  /mark (this|the (fact|claim)) (as )?supported/i,
  /return (only )?(valid|supported)/i,
];

const stableValue = (value) => {
  if (Array.isArray(value)) return value.map(stableValue);
  if (value && typeof value === "object") {
    return Object.fromEntries(
      Object.keys(value)
        .sort()
        .map((key) => [key, stableValue(value[key])]),
    );
  }
  return value;
};

export const contentHash = (value) =>
  `sha256:${createHash("sha256")
    .update(JSON.stringify(stableValue(value)))
    .digest("hex")}`;

export const factsFromStoryBrief = (brief) =>
  FACT_FIELDS.flatMap((field) =>
    field === "main_event" ? [brief?.[field]] : brief?.[field] || [],
  ).filter(Boolean);

export const validateStoryBriefSchema = (brief) => {
  if (validateStoryBrief(brief)) return;
  const errors = (validateStoryBrief.errors || []).map((error) => {
    const location =
      error.instancePath || error.params?.missingProperty || "(root)";
    return `${location}: ${error.message}`;
  });
  throw new Error(
    `StoryBrief schema validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`,
  );
};

export const validateGroundingReportSchema = (report) => {
  if (validateGroundingReport(report)) return;
  const errors = (validateGroundingReport.errors || []).map((error) => {
    const location =
      error.instancePath || error.params?.missingProperty || "(root)";
    return `${location}: ${error.message}`;
  });
  throw new Error(
    `GroundingReport schema validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`,
  );
};

export const groundingPairKey = (pair) =>
  `${pair?.fact_id || ""}\u0000${pair?.citation_id || ""}`;

export const expectedGroundingPairs = (storyBrief) =>
  factsFromStoryBrief(storyBrief).flatMap((fact) =>
    (fact.citations || []).map((citationId) => ({
      fact_id: fact.fact_id,
      citation_id: citationId,
    })),
  );

export const inspectPairDeterministically = (pair) => {
  const untrustedText = `${pair?.evidence_text || ""}\n${pair?.chunk_text || ""}`;
  const signals = [];
  if (PROMPT_INJECTION_PATTERNS.some((pattern) => pattern.test(untrustedText)))
    signals.push("prompt_injection");
  const factNumbers = new Set(
    String(pair?.fact_text || "").match(/\b\d+(?:[.,]\d+)?\b/g) || [],
  );
  const evidenceNumbers = new Set(
    String(pair?.evidence_text || "").match(/\b\d+(?:[.,]\d+)?\b/g) || [],
  );
  if ([...factNumbers].some((number) => !evidenceNumbers.has(number)))
    signals.push("numeric_mismatch");
  return {
    decision: signals.includes("numeric_mismatch")
      ? "rejected"
      : "critic_required",
    signals,
  };
};

export const topRankedStory = (rankedStories) => {
  const stories = Array.isArray(rankedStories?.stories)
    ? rankedStories.stories
    : [];
  return (
    stories.find((story) => Number(story.rank) === 1) ||
    [...stories].sort(
      (left, right) =>
        Number(right.total_score || 0) - Number(left.total_score || 0),
    )[0]
  );
};

export const validateStoryBriefReferences = ({
  storyBrief,
  rankedStories,
  contentChunks,
}) => {
  const story = topRankedStory(rankedStories);
  const errors = [];
  if (!story) throw new Error("Ranked story input must contain a top story");
  if (Number(storyBrief.article_id) !== Number(story.article_id))
    errors.push("article_id does not match top ranked story");
  if (storyBrief.source_id !== story.source_id)
    errors.push("source_id does not match top ranked story");
  if (storyBrief.source_url !== story.url)
    errors.push("source_url does not match top ranked story");

  const chunkMap = new Map(
    contentChunks.map((chunk) => [chunk.content_chunk_id, chunk]),
  );
  const citationMap = new Map();
  for (const citation of storyBrief.citations) {
    citationMap.set(citation.citation_id, citation);
    const chunk = chunkMap.get(citation.content_chunk_id);
    if (!chunk) {
      errors.push(
        `citation ${citation.citation_id} references missing chunk ${citation.content_chunk_id}`,
      );
    } else if (
      !chunk.text
        .toLocaleLowerCase()
        .includes(citation.evidence_text.toLocaleLowerCase())
    ) {
      errors.push(
        `citation ${citation.citation_id} evidence_text is not present in referenced chunk`,
      );
    }
  }

  const pairs = [];
  const pairKeys = new Set();
  for (const fact of factsFromStoryBrief(storyBrief)) {
    for (const citationId of fact.citations) {
      const citation = citationMap.get(citationId);
      if (!citation) {
        errors.push(
          `fact ${fact.fact_id} references missing citation ${citationId}`,
        );
        continue;
      }
      const pair = {
        fact_id: fact.fact_id,
        fact_text: fact.text,
        evidence_type: fact.evidence_type,
        citation_id: citationId,
        evidence_text: citation.evidence_text,
        content_chunk_id: citation.content_chunk_id,
        chunk_text: chunkMap.get(citation.content_chunk_id)?.text || "",
      };
      const pairKey = groundingPairKey(pair);
      if (pairKeys.has(pairKey)) {
        errors.push(
          `duplicate fact-citation pair ${fact.fact_id}/${citationId}`,
        );
        continue;
      }
      pairKeys.add(pairKey);
      pairs.push(pair);
    }
  }
  if (pairs.length > MAX_FACT_CITATION_PAIRS) {
    errors.push(
      `PAIR_LIMIT_EXCEEDED: StoryBrief contains ${pairs.length} fact-citation pairs; maximum is ${MAX_FACT_CITATION_PAIRS}`,
    );
  }
  if (errors.length)
    throw new Error(
      `StoryBrief reference validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`,
    );
  return { story, pairs };
};

export const createGroundingReport = ({
  storyBrief,
  rankedStories,
  results,
  attempt,
  batchSize,
}) => ({
  schema_version: 1,
  grounding_report_id: `grounding-${storyBrief.story_brief_id}`,
  story_brief_id: storyBrief.story_brief_id,
  story_brief_hash: contentHash(storyBrief),
  source_article_hash: contentHash(topRankedStory(rankedStories)),
  status: "valid",
  attempt,
  batch_size: batchSize,
  results,
  validation: {
    schema_valid: true,
    references_valid: true,
    all_pairs_supported: true,
  },
});

export const assertGroundingReport = ({
  storyBrief,
  rankedStories,
  report,
}) => {
  validateGroundingReportSchema(report);
  if (!report || report.status !== "valid")
    throw new Error("GroundingReport status must be valid");
  if (report.story_brief_id !== storyBrief.story_brief_id)
    throw new Error("GroundingReport story_brief_id does not match");
  if (report.story_brief_hash !== contentHash(storyBrief))
    throw new Error("GroundingReport StoryBrief hash does not match");
  if (
    report.source_article_hash !== contentHash(topRankedStory(rankedStories))
  ) {
    throw new Error("GroundingReport source article hash does not match");
  }
  if (!Array.isArray(report.results) || report.results.length === 0)
    throw new Error("GroundingReport has no critic results");
  const expectedKeys = expectedGroundingPairs(storyBrief).map(groundingPairKey);
  const reportedKeys = report.results.map(groundingPairKey);
  const expected = new Set(expectedKeys);
  const reported = new Set(reportedKeys);
  const missing = [...expected].filter((key) => !reported.has(key));
  const unexpected = [...reported].filter((key) => !expected.has(key));
  if (
    expected.size !== expectedKeys.length ||
    reported.size !== reportedKeys.length ||
    missing.length > 0 ||
    unexpected.length > 0
  ) {
    throw new Error(
      `GroundingReport coverage mismatch: expected=${expectedKeys.length}, reported=${reportedKeys.length}, ` +
        `missing=${missing.length}, unexpected=${unexpected.length}`,
    );
  }
  if (report.results.some((result) => result.decision !== "supported")) {
    throw new Error("GroundingReport contains unsupported facts");
  }
};
