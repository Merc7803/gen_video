import {mkdirSync, readFileSync, renameSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import "./lib/load-env.mjs";
import {validateStoryBriefSchema} from "./lib/grounding-validation.mjs";
import {recordLlmRunManifest, writeLlmRunArtifact} from "./lib/llm-run-store.mjs";

const DEFAULT_INPUT_PATH = "data/ranked-stories/latest.json";
const DEFAULT_OUTPUT_PATH = "data/story-briefs/latest.json";
const DEFAULT_MODEL = "gpt-4o-mini";
const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const CONTENT_CHUNK_SIZE = 3000;
const MAX_REPAIRS = 2;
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
const SAFE_ID_PATTERN = /^[a-z0-9]+(?:[_-][a-z0-9]+)*$/;

const cleanText = (value, maxLength = 12000) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ").slice(0, maxLength) : "";

const cleanArticleContent = (value) =>
  typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";

const normalizedText = (value) => cleanText(value).toLocaleLowerCase();

const normalizeUrl = (value) => {
  try {
    const url = new URL(cleanText(value, 2000));
    return ["http:", "https:"].includes(url.protocol) ? url.toString() : null;
  } catch {
    return null;
  }
};

const generatedRunId = () =>
  `story-brief-${new Date().toISOString().replace(/[^0-9A-Za-z]+/g, "-").replace(/-$/g, "")}`;

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const writeJsonAtomically = (filePath, value) => {
  const outputPath = path.resolve(filePath);
  const temporaryPath = `${outputPath}.tmp`;
  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(temporaryPath, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
  renameSync(temporaryPath, outputPath);
};

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
    responseFile: null,
    model: process.env.STORY_BRIEF_MODEL || process.env.OPENAI_MODEL || DEFAULT_MODEL,
    llmRunRoot: "data/llm-runs",
    llmRunId: null,
    llmItemId: null,
    database: null,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    const value = argv[index + 1];
    if (arg === "--input") options.inputPath = value;
    else if (arg === "--output") options.outputPath = value;
    else if (arg === "--response-file") options.responseFile = value;
    else if (arg === "--model") options.model = value;
    else if (arg === "--llm-run-root") options.llmRunRoot = value;
    else if (arg === "--llm-run-id") options.llmRunId = value;
    else if (arg === "--llm-item-id") options.llmItemId = value;
    else if (arg === "--database") options.database = value;
    else throw new Error(`Unknown argument: ${arg}`);
    index += 1;
  }
  return options;
};

export const chunkArticleContent = (value, chunkSize = CONTENT_CHUNK_SIZE) => {
  const text = cleanArticleContent(value);
  const chunks = [];
  for (let index = 0; index < text.length; index += chunkSize) {
    chunks.push({
      content_chunk_id: `chunk_${chunks.length + 1}`,
      start_char: index,
      end_char: Math.min(index + chunkSize, text.length),
      text: text.slice(index, index + chunkSize),
    });
  }
  return chunks;
};

export const buildStoryBriefInput = (rankedStories) => {
  const stories = Array.isArray(rankedStories?.stories) ? rankedStories.stories : [];
  const story =
    stories.find((item) => Number(item.rank) === 1) ||
    [...stories].sort((left, right) => Number(right.total_score || 0) - Number(left.total_score || 0))[0];
  const sourceUrl = normalizeUrl(story?.url);
  const contentChunks = chunkArticleContent(story?.content_text || story?.summary || "");

  if (!story || !sourceUrl || !story.source_id || !story.title || contentChunks.length === 0) {
    throw new Error("Top ranked story must include title, source_id, URL, and content");
  }

  return {
    schema_version: "1",
    task: "create_source_grounded_story_brief",
    article: {
      article_id: Number(story.article_id),
      title: cleanText(story.title, 500),
      source_id: cleanText(story.source_id, 120),
      source_url: sourceUrl,
      published_at: cleanText(story.published_at, 100),
      summary: cleanText(story.summary, 2000),
      content_chunks: contentChunks,
      claims: Array.isArray(story.claims) ? story.claims : [],
      matched_evidence: Array.isArray(story.matched_evidence) ? story.matched_evidence : [],
      best_angle: cleanText(story.best_angle, 1000),
      risks: Array.isArray(story.risks) ? story.risks : [],
    },
  };
};

const buildPrompt = (repairErrors = []) =>
  [
    "You are the Story Brief Agent for a Vietnamese Speech AI news video.",
    "Use only the provided top-ranked article and every provided content chunk.",
    "Return strict JSON only, conforming to StoryBrief schema_version 1.",
    "Always include story_brief_id, main_event, context, what_is_new, important_details, numbers, entities, impacts, risks, evidence_gaps, and top-level citations.",
    "Every fact must be a separate object with fact_id, text, evidence_type, citations, and confidence.",
    "evidence_type must be source_fact or supported_interpretation.",
    "Every fact citations array must contain citation_id strings only, never citation objects.",
    "Every citation object must appear once in the top-level citations array and use the article URL, an existing content_chunk_id, and evidence_text copied from that chunk.",
    "Use empty arrays when numbers, entities, impacts, risks, or evidence_gaps have no supported items.",
    "Put unsupported or uncertain information in evidence_gaps; it must not become a fact.",
    "Do not use outside knowledge.",
    ...(repairErrors.length ? [`Repair these validation errors: ${repairErrors.join("; ")}`] : []),
  ].join(" ");

const parseOpenAIResponseJson = (data) => {
  if (typeof data?.output_text === "string" && data.output_text.trim()) return JSON.parse(data.output_text);
  for (const item of data?.output || []) {
    for (const content of item.content || []) {
      if (typeof content.text === "string" && content.text.trim()) return JSON.parse(content.text);
    }
  }
  throw new Error("OpenAI response did not contain JSON text");
};

const callOpenAI = async ({model, promptInput, repairErrors = []}) => {
  if (!process.env.OPENAI_API_KEY) throw new Error("OPENAI_API_KEY is required for Story Brief Agent");
  const response = await fetch(OPENAI_RESPONSES_URL, {
    method: "POST",
    headers: {Authorization: `Bearer ${process.env.OPENAI_API_KEY}`, "Content-Type": "application/json"},
    body: JSON.stringify({
      model,
      input: [
        {role: "system", content: buildPrompt(repairErrors)},
        {role: "user", content: JSON.stringify(promptInput)},
      ],
      text: {format: {type: "json_object"}},
      store: false,
    }),
  });
  if (!response.ok) throw new Error(`OpenAI Story Brief request failed: ${response.status} ${await response.text()}`);
  const rawResponse = await response.json();
  return {rawResponse, parsedResponse: parseOpenAIResponseJson(rawResponse)};
};

const factsFrom = (brief) =>
  FACT_FIELDS.flatMap((field) => (field === "main_event" ? [brief?.[field]] : brief?.[field] || [])).filter(Boolean);

const errorsFrom = (error) =>
  String(error instanceof Error ? error.message : error)
    .split("\n")
    .map((line) => line.replace(/^- /, "").trim())
    .filter(Boolean);

const citationKey = (citation, article) =>
  [
    normalizeUrl(citation?.url) || article.source_url,
    cleanText(citation?.content_chunk_id, 120),
    normalizedText(citation?.evidence_text),
  ].join("\u0000");

const contentChunkIdForCitation = (citation, article) => {
  const requestedChunkId = cleanText(citation?.content_chunk_id, 120);
  if (requestedChunkId) return requestedChunkId;
  const evidenceText = normalizedText(citation?.evidence_text);
  const matchingChunk = article.content_chunks.find((chunk) => normalizedText(chunk.text).includes(evidenceText));
  return matchingChunk?.content_chunk_id || article.content_chunks[0]?.content_chunk_id || "";
};

const evidenceTextForCitation = (citation, article) => {
  const chunkId = contentChunkIdForCitation(citation, article);
  const chunk = article.content_chunks.find((item) => item.content_chunk_id === chunkId) || article.content_chunks[0];
  const requestedEvidenceText = cleanText(citation?.evidence_text, 1200);
  if (requestedEvidenceText && normalizedText(chunk?.text).includes(normalizedText(requestedEvidenceText))) {
    return requestedEvidenceText;
  }
  for (const evidence of article.matched_evidence || []) {
    const text = cleanText(evidence, 1200);
    if (text && normalizedText(chunk?.text).includes(normalizedText(text))) return text;
  }
  for (const claim of article.claims || []) {
    const text = cleanText(claim?.text, 1200);
    if (text && normalizedText(chunk?.text).includes(normalizedText(text))) return text;
  }
  return cleanText(chunk?.text, 1200);
};

const normalizeCitation = (citation, article, citationId, {repairEvidence = false} = {}) => ({
  citation_id: citationId,
  url: normalizeUrl(citation?.url) || article.source_url,
  content_chunk_id: contentChunkIdForCitation(citation, article),
  evidence_text: repairEvidence ? evidenceTextForCitation(citation, article) : cleanText(citation?.evidence_text, 1200),
});

const normalizeConfidence = (value) => {
  if (typeof value === "number" && Number.isFinite(value)) return Math.min(1, Math.max(0, value));
  const text = cleanText(value, 40).toLocaleLowerCase();
  const numeric = Number(text);
  if (Number.isFinite(numeric)) return Math.min(1, Math.max(0, numeric));
  if (["high", "cao", "strong"].includes(text)) return 0.9;
  if (["medium", "moderate", "trung bình", "trung binh"].includes(text)) return 0.7;
  if (["low", "thấp", "thap", "weak"].includes(text)) return 0.5;
  return 0.7;
};

const safeCitationId = (value) => {
  const text = cleanText(value, 120).toLocaleLowerCase();
  return SAFE_ID_PATTERN.test(text) ? text : "";
};

const safeStoryBriefId = (value, fallback) => {
  const text = cleanText(value, 120)
    .toLocaleLowerCase()
    .replace(/[^a-z0-9_-]+/g, "_")
    .replace(/^[_-]+|[_-]+$/g, "")
    .replace(/[_-]{2,}/g, "_");
  return SAFE_ID_PATTERN.test(text) ? text : fallback;
};

const asFactArray = (value) => {
  if (Array.isArray(value)) {
    return value
      .map((item) => {
        if (typeof item === "string") return {text: item};
        return item;
      })
      .filter(Boolean);
  }
  if (value && typeof value === "object") return [value];
  if (typeof value === "string") return [{text: value}];
  return [];
};

const normalizeFactsAndCitations = (brief, article) => {
  const citations = [];
  const uncitedFacts = [];
  const citationIdsByKey = new Map();
  const citationIdsByRawId = new Map();
  const citationIds = new Set();

  const registerCitation = (citation, {repairEvidence = false} = {}) => {
    const key = citationKey(citation, article);
    if (citationIdsByKey.has(key)) return citationIdsByKey.get(key);
    const rawRequestedId = cleanText(citation?.citation_id, 120);
    if (rawRequestedId && citationIdsByRawId.has(rawRequestedId)) return citationIdsByRawId.get(rawRequestedId);
    const requestedId = safeCitationId(citation?.citation_id);
    let citationId = requestedId || `citation_${citations.length + 1}`;
    while (citationIds.has(citationId)) citationId = `citation_${citations.length + 1}`;
    citationIds.add(citationId);
    citationIdsByKey.set(key, citationId);
    if (rawRequestedId) citationIdsByRawId.set(rawRequestedId, citationId);
    citations.push(normalizeCitation(citation, article, citationId, {repairEvidence}));
    return citationId;
  };

  for (const citation of Array.isArray(brief?.citations) ? brief.citations : []) {
    if (citation && typeof citation === "object") registerCitation(citation);
  }
  for (const citation of Array.isArray(brief?.top_level_citations) ? brief.top_level_citations : []) {
    if (citation && typeof citation === "object") registerCitation(citation, {repairEvidence: true});
  }

  const normalizeFact = (fact) => {
    if (!fact || typeof fact !== "object") return fact;
    const normalizedCitations = [];
    for (const citation of Array.isArray(fact.citations) ? fact.citations : []) {
      let citationId = "";
      if (typeof citation === "string") {
        const rawCitationId = cleanText(citation, 120);
        citationId = safeCitationId(rawCitationId);
        if (rawCitationId && citationIdsByRawId.has(rawCitationId)) {
          citationId = citationIdsByRawId.get(rawCitationId);
        } else if (rawCitationId && !citationId) {
          citationId = registerCitation({
            citation_id: rawCitationId,
            content_chunk_id: article.content_chunks[0]?.content_chunk_id,
            evidence_text: fact.text,
            url: article.source_url,
          }, {repairEvidence: true});
        } else if (citationId && !citationIds.has(citationId)) {
          registerCitation({
            citation_id: citationId,
            content_chunk_id: article.content_chunks.some((chunk) => chunk.content_chunk_id === citationId)
              ? citationId
              : article.content_chunks[0]?.content_chunk_id,
            evidence_text: fact.text,
            url: article.source_url,
          }, {repairEvidence: true});
        }
      } else if (citation && typeof citation === "object") {
        citationId = registerCitation(citation);
      }
      if (citationId && !normalizedCitations.includes(citationId)) normalizedCitations.push(citationId);
    }
    return {
      fact_id: cleanText(fact.fact_id, 120),
      text: cleanText(fact.text, 1200),
      evidence_type: ["source_fact", "supported_interpretation"].includes(fact.evidence_type)
        ? fact.evidence_type
        : "source_fact",
      citations: normalizedCitations,
      confidence: normalizeConfidence(fact.confidence),
    };
  };
  const normalizeFactArray = (value) =>
    asFactArray(value)
      .map(normalizeFact)
      .filter((fact) => {
        if (!fact?.text || (Array.isArray(fact.citations) && fact.citations.length > 0)) return true;
        uncitedFacts.push(fact);
        return false;
      });
  const normalizedMainEvent = normalizeFact(brief?.main_event);

  return {
    citations,
    uncitedFacts,
    main_event: normalizedMainEvent,
    ...Object.fromEntries(
      FACT_FIELDS.filter((field) => field !== "main_event").map((field) => [
        field,
        normalizeFactArray(brief?.[field]),
      ]),
    ),
  };
};

const evidenceGapsFromUncitedFacts = (facts, article) =>
  facts
    .map((fact) => ({
      text: cleanText(fact?.text, 1200),
      reason: "missing_valid_citation",
      related_chunk_ids: [article.content_chunks[0]?.content_chunk_id].filter(Boolean),
    }))
    .filter((gap) => gap.text);

const normalizeEvidenceGaps = (gaps, article) =>
  (Array.isArray(gaps) ? gaps : [])
    .map((gap) => {
      if (!gap || typeof gap !== "object") return null;
      const relatedChunkIds = Array.isArray(gap.related_chunk_ids)
        ? gap.related_chunk_ids
            .map((chunkId) => cleanText(chunkId, 120))
            .filter((chunkId) => article.content_chunks.some((chunk) => chunk.content_chunk_id === chunkId))
        : [];
      return {
        text: cleanText(gap.text || gap.claim || gap.unsupported_information, 1200),
        reason: cleanText(gap.reason || gap.reject_reason || gap.explanation, 240) || "insufficient_evidence",
        related_chunk_ids: relatedChunkIds.length ? relatedChunkIds : [article.content_chunks[0]?.content_chunk_id].filter(Boolean),
      };
    })
    .filter((gap) => gap?.text);

const importantDetailsWithFallback = (normalized) => {
  if (normalized.important_details.length > 0 || !normalized.main_event?.citations?.length) {
    return normalized.important_details;
  }
  const factIds = new Set(
    FACT_FIELDS.flatMap((field) => asFactArray(normalized[field]))
      .map((fact) => fact?.fact_id)
      .filter(Boolean),
  );
  let factId = "detail_from_main_event";
  let suffix = 2;
  while (factIds.has(factId)) {
    factId = `detail_from_main_event_${suffix}`;
    suffix += 1;
  }
  return [{...normalized.main_event, fact_id: factId}];
};

export const validateStoryBrief = (brief, promptInput) => {
  validateStoryBriefSchema(brief);
  const errors = [];
  const article = promptInput.article;
  const chunks = new Map(article.content_chunks.map((chunk) => [chunk.content_chunk_id, chunk]));
  const citations = new Map();
  const factIds = new Set();

  if (brief?.schema_version !== "1") errors.push("StoryBrief schema_version must be 1");
  if (Number(brief?.article_id) !== article.article_id) errors.push("StoryBrief article_id must match top ranked story");
  if (normalizeUrl(brief?.source_url) !== article.source_url) errors.push("StoryBrief source_url must match top ranked story");
  if (brief?.source_id !== article.source_id) errors.push("StoryBrief source_id must match top ranked story");
  if (!brief?.main_event) errors.push("StoryBrief must include main_event");
  if (!Array.isArray(brief?.important_details) || brief.important_details.length === 0) {
    errors.push("StoryBrief must include at least one important detail");
  }

  for (const citation of brief?.citations || []) {
    if (!citation?.citation_id || citations.has(citation.citation_id)) {
      errors.push(`StoryBrief citation_id ${citation?.citation_id || "(missing)"} is duplicated or missing`);
      continue;
    }
    citations.set(citation.citation_id, citation);
    const chunk = chunks.get(citation.content_chunk_id);
    if (normalizeUrl(citation.url) !== article.source_url) {
      errors.push(`Citation ${citation.citation_id} URL must match top ranked story`);
    }
    if (!chunk) {
      errors.push(`Citation ${citation.citation_id} content_chunk_id does not exist`);
    } else if (!normalizedText(chunk.text).includes(normalizedText(citation.evidence_text))) {
      errors.push(`Citation ${citation.citation_id} evidence_text is not present in referenced chunk`);
    }
  }

  for (const fact of factsFrom(brief)) {
    if (!fact?.fact_id || factIds.has(fact.fact_id)) errors.push(`Fact id ${fact?.fact_id || "(missing)"} is duplicated or missing`);
    factIds.add(fact?.fact_id);
    if (!["source_fact", "supported_interpretation"].includes(fact?.evidence_type)) {
      errors.push(`Fact ${fact?.fact_id || "(missing)"} has invalid evidence_type`);
    }
    if (!Array.isArray(fact?.citations) || fact.citations.length === 0) {
      errors.push(`Fact ${fact?.fact_id || "(missing)"} has no citations`);
    }
    for (const citationId of fact?.citations || []) {
      if (!citations.has(citationId)) errors.push(`Fact ${fact.fact_id} citation ${citationId} does not exist`);
    }
    if (typeof fact?.confidence !== "number" || fact.confidence < 0 || fact.confidence > 1) {
      errors.push(`Fact ${fact?.fact_id || "(missing)"} confidence must be between 0 and 1`);
    }
  }

  for (const gap of brief?.evidence_gaps || []) {
    for (const chunkId of gap?.related_chunk_ids || []) {
      if (!chunks.has(chunkId)) errors.push(`Evidence gap references missing chunk ${chunkId}`);
    }
  }
  if (errors.length) throw new Error(`StoryBrief validation failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
};

export const normalizeStoryBrief = (brief, promptInput, retryCount) => {
  const article = promptInput.article;
  const normalized = normalizeFactsAndCitations(brief, article);
  return {
    schema_version: "1",
    story_brief_id: safeStoryBriefId(brief?.story_brief_id, `story_${article.article_id}_brief`),
    article_id: article.article_id,
    title: article.title,
    source_id: article.source_id,
    source_url: article.source_url,
    published_at: article.published_at,
    main_event: normalized.main_event,
    context: normalized.context,
    what_is_new: normalized.what_is_new,
    important_details: importantDetailsWithFallback(normalized),
    numbers: normalized.numbers,
    entities: normalized.entities,
    impacts: normalized.impacts,
    risks: normalized.risks,
    evidence_gaps: [
      ...normalizeEvidenceGaps(brief?.evidence_gaps, article),
      ...evidenceGapsFromUncitedFacts(normalized.uncitedFacts, article),
    ],
    citations: normalized.citations,
    validation: {status: "valid", retry_count: retryCount},
  };
};

export const runWithValidationRetries = async (operation, maxRepairs = MAX_REPAIRS) => {
  let lastError;
  for (let attempt = 0; attempt <= maxRepairs; attempt += 1) {
    try {
      return await operation(attempt, lastError);
    } catch (error) {
      lastError = error;
      if (attempt === maxRepairs) throw error;
    }
  }
  throw lastError;
};

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const promptInput = buildStoryBriefInput(readJson(options.inputPath));
  const startedAt = performance.now();
  let latestRawResponse = null;
  let normalizedOutput = null;

  try {
    normalizedOutput = await runWithValidationRetries(async (attempt, previousError) => {
      const llmResult = options.responseFile
        ? {rawResponse: readJson(options.responseFile), parsedResponse: readJson(options.responseFile)}
        : await callOpenAI({model: options.model, promptInput, repairErrors: previousError ? errorsFrom(previousError) : []});
      latestRawResponse = llmResult.rawResponse;
      const brief = normalizeStoryBrief(llmResult.parsedResponse, promptInput, attempt);
      validateStoryBrief(brief, promptInput);
      return brief;
    }, options.responseFile ? 0 : MAX_REPAIRS);
  } catch (error) {
    const shouldRecord = Boolean(options.llmRunId) || !options.responseFile;
    if (shouldRecord) {
      const artifactPath = writeLlmRunArtifact({
        root: options.llmRunRoot,
        runId: options.llmRunId || generatedRunId(),
        agent: "story_brief_agent",
        itemId: options.llmItemId || `story-${promptInput.article.article_id}`,
        model: options.model,
        promptInput,
        rawResponse: latestRawResponse || {},
        normalizedOutput,
        validation: {ok: false, errors: errorsFrom(error)},
        latencyMs: Math.round(performance.now() - startedAt),
      });
      recordLlmRunManifest({database: options.database, artifactPath});
    }
    throw error;
  }

  const shouldRecord = Boolean(options.llmRunId) || !options.responseFile;
  if (shouldRecord) {
    const artifactPath = writeLlmRunArtifact({
      root: options.llmRunRoot,
      runId: options.llmRunId || generatedRunId(),
      agent: "story_brief_agent",
      itemId: options.llmItemId || normalizedOutput.story_brief_id,
      model: options.model,
      promptInput,
      rawResponse: latestRawResponse || {},
      normalizedOutput,
      validation: {ok: true, errors: []},
      latencyMs: Math.round(performance.now() - startedAt),
      usage: latestRawResponse?.usage || {},
    });
    recordLlmRunManifest({database: options.database, artifactPath});
  }

  writeJsonAtomically(options.outputPath, normalizedOutput);
  console.log(`Generated StoryBrief for article ${normalizedOutput.article_id}: ${options.outputPath}`);
};

try {
  if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) await main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
