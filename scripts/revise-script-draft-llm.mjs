import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import "./lib/load-env.mjs";
import {
  applyTargetedRevision,
  boundedArticleContext,
  isHolisticRevision,
  revisionTargetSectionIds,
} from "./lib/script-critic.mjs";
import {writeLlmFailureArtifacts} from "./lib/llm-failure-artifacts.mjs";
import {withLlmRetries} from "./lib/llm-retry-policy.mjs";
import {writeLlmRunArtifact} from "./lib/llm-run-store.mjs";

const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const MAX_REVISION_NARRATION_CHARS = 180;
const MIN_HOLISTIC_REVISION_SECTIONS = 10;
const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));
const writeJson = (filePath, value) => {
  const resolved = path.resolve(filePath);
  mkdirSync(path.dirname(resolved), {recursive: true});
  writeFileSync(resolved, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
};
const parseArgs = (argv) => {
  const options = {
    script: "data/script-drafts/latest.json",
    critique: "data/script-critiques/latest.json",
    output: "data/script-drafts/latest.json",
    responseFile: null,
    model: process.env.SCRIPT_WRITER_MODEL || process.env.OPENAI_MODEL || "gpt-4o-mini",
    llmRunRoot: "data/llm-runs",
    llmRunId: null,
    round: 1,
    storyBrief: "data/story-briefs/latest.json",
    groundingReport: "data/grounding-reports/latest.json",
    rankedStories: "data/ranked-stories/latest.json",
  };
  const mappings = {"--script": "script", "--critique": "critique", "--output": "output", "--response-file": "responseFile", "--model": "model", "--llm-run-root": "llmRunRoot", "--llm-run-id": "llmRunId", "--story-brief": "storyBrief", "--grounding-report": "groundingReport", "--ranked-stories": "rankedStories"};
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === "--round") {
      options.round = Number(argv[index + 1]);
      index += 1;
    } else if (mappings[argv[index]]) {
      options[mappings[argv[index]]] = argv[index + 1];
      index += 1;
    } else throw new Error(`Unknown argument: ${argv[index]}`);
  }
  return options;
};
const parseResponse = (data) => {
  if (data.script_draft) return data.script_draft;
  if (data.script) return data.script;
  if (typeof data.output_text === "string") return JSON.parse(data.output_text);
  for (const item of data.output || []) for (const content of item.content || []) if (content.text) return JSON.parse(content.text);
  return data;
};
const asValidationError = (error, rawResponse = null) => {
  error.name = error.name === "SyntaxError" ? "SyntaxError" : "SchemaValidationError";
  error.validationErrors = [error.message];
  error.rawResponse = rawResponse;
  return error;
};
export const buildRevisionPromptInput = ({
  script,
  critique,
  storyBrief,
  groundingReport,
  rankedStories,
  previousValidationErrors = [],
}) => ({
  script,
  critique,
  revision_constraints: {
    max_narration_chars_per_section: MAX_REVISION_NARRATION_CHARS,
    min_sections_when_revising_whole_script: Math.min(
      MIN_HOLISTIC_REVISION_SECTIONS,
      Array.isArray(script?.sections) ? script.sections.length : MIN_HOLISTIC_REVISION_SECTIONS,
    ),
    note: "Keep sections short enough for voice pacing. For holistic revisions, keep enough distinct beats instead of collapsing the script.",
  },
  story_brief: storyBrief,
  grounding_report: {
    story_brief_id: groundingReport?.story_brief_id,
    status: groundingReport?.status,
    results: groundingReport?.results || [],
    validation: groundingReport?.validation || {},
  },
  ranked_story: boundedArticleContext(rankedStories),
  previous_validation_errors: previousValidationErrors,
});
export const normalizeRevisionSourceLocks = ({original, proposed, critique}) => {
  const proposedById = new Map((proposed.sections || []).map((section) => [section.section_id, section]));
  const holistic = isHolisticRevision(critique);
  const proposedSections = proposed.sections || [];
  let sectionTemplate = holistic ? proposedSections : original.sections || [];
  if (holistic && (original.sections || []).length >= 5) {
    const minSections = Math.min(MIN_HOLISTIC_REVISION_SECTIONS, original.sections.length);
    const retainedIds = new Set(sectionTemplate.map((section) => section.section_id));
    const restoredSections = (original.sections || [])
      .filter((section) => !retainedIds.has(section.section_id))
      .slice(0, Math.max(0, minSections - sectionTemplate.length));
    sectionTemplate = [...sectionTemplate, ...restoredSections];
  }
  const normalized = {
    ...proposed,
    narrative_outline_id: proposed.narrative_outline_id || original.narrative_outline_id,
    source_links: original.source_links,
    claim_mappings: original.claim_mappings,
    sections: sectionTemplate.map((candidate) => {
      const locked = (original.sections || []).find((section) => section.section_id === candidate.section_id);
      if (!locked) return candidate;
      const section = proposedById.get(locked.section_id) || locked;
      const narrowedClaims = Array.isArray(section.claims_ref)
        ? section.claims_ref.filter((claimId) => locked.claims_ref.includes(claimId))
        : [];
      return {
        ...section,
        story_id: locked.story_id,
        claims_ref: narrowedClaims.length > 0 ? narrowedClaims : locked.claims_ref,
        citations: locked.citations,
      };
    }),
  };
  normalized.continuous_narration =
    proposed.continuous_narration ||
    normalized.sections.map((section) => section.narration).filter(Boolean).join(" ");
  return normalized;
};

const envelopeError = (errors) => {
  const error = new Error(errors.join("; "));
  error.name = "SchemaValidationError";
  error.validationErrors = errors;
  return error;
};

export const validateRevisionQualityEnvelope = ({original, proposed, critique}) => {
  const errors = [];
  const originalSections = Array.isArray(original?.sections) ? original.sections : [];
  const proposedSections = Array.isArray(proposed?.sections) ? proposed.sections : [];
  const targetIds = new Set(revisionTargetSectionIds({script: original, critique}));
  const holistic = isHolisticRevision(critique);
  if (holistic && originalSections.length >= 5) {
    const minSections = Math.min(MIN_HOLISTIC_REVISION_SECTIONS, originalSections.length);
    if (proposedSections.length < minSections) {
      errors.push(
        `Holistic revision must keep at least ${minSections} sections; received ${proposedSections.length}.`,
      );
    }
  }
  if (holistic) {
    const originalClaims = new Set(
      originalSections.flatMap((section) => (Array.isArray(section.claims_ref) ? section.claims_ref : [])),
    );
    const proposedClaims = new Set(
      proposedSections.flatMap((section) => (Array.isArray(section.claims_ref) ? section.claims_ref : [])),
    );
    const missingClaims = [...originalClaims].filter((claimId) => !proposedClaims.has(claimId));
    if (missingClaims.length > 0) {
      errors.push(
        `Holistic revision must preserve original claim coverage; missing claims: ${missingClaims.join(", ")}.`,
      );
    }
  }
  const sectionsToCheck = holistic
    ? proposedSections
    : proposedSections.filter((section) => targetIds.has(section.section_id));
  for (const section of sectionsToCheck) {
    const narrationLength = String(section.narration || "").trim().length;
    if (narrationLength > MAX_REVISION_NARRATION_CHARS) {
      errors.push(
        `Section ${section.section_id} narration must be <= ${MAX_REVISION_NARRATION_CHARS} characters; received ${narrationLength}.`,
      );
    }
  }
  return {ok: errors.length === 0, errors};
};

const normalizeAndApplyRevision = ({original, proposed, critique}) => {
  const normalized = normalizeRevisionSourceLocks({original, proposed, critique});
  const envelope = validateRevisionQualityEnvelope({original, proposed: normalized, critique});
  if (!envelope.ok) throw envelopeError(envelope.errors);
  return applyTargetedRevision({original, proposed: normalized, critique});
};

const callOpenAI = async ({model, script, critique, storyBrief, groundingReport, rankedStories, previousValidationErrors = []}) => {
  if (!process.env.OPENAI_API_KEY) throw new Error("OPENAI_API_KEY is required for targeted Script Writer revision");
  const response = await fetch(OPENAI_RESPONSES_URL, {
    method: "POST",
    headers: {Authorization: `Bearer ${process.env.OPENAI_API_KEY}`, "Content-Type": "application/json"},
    body: JSON.stringify({
      model,
      input: [
        {role: "system", content: "Revise the ScriptDraft to resolve every must_fix finding. Findings about clarity, structure, or repetition apply to the whole narrative, so improve all sections holistically. Pacing findings usually target the densest section: shorten that section instead of collapsing the whole script unless the critique also asks for structure or repetition fixes. Keep each section narration at or below 180 characters. For holistic revisions, keep at least 10 distinct narrative beats when the original has 10 or more sections, and preserve coverage of every existing claims_ref somewhere in the revised script. You may remove or reorder redundant sections and narrow each retained section's claims_ref to only the existing claims it actually narrates, but do not drop a claim from the whole script. Never add a new section_id, claim reference, citation, or factual meaning. Every retained section must add distinct useful information; compare narrations pairwise and remove the weaker one when two sections express the same fact or impact. Remove English source-title fallback narration, repetition, vague filler, and unsupported conclusions. Create concise transitions, strengthen the sourced hook, and preserve a natural Vietnamese news-explainer flow. Use only the supplied StoryBrief, valid GroundingReport, and ranked article. Return the complete ScriptDraft JSON."},
        {role: "user", content: JSON.stringify(buildRevisionPromptInput({script, critique, storyBrief, groundingReport, rankedStories, previousValidationErrors}))},
      ],
      text: {format: {type: "json_object"}},
      store: false,
    }),
    signal: AbortSignal.timeout(Number(process.env.SCRIPT_REVISION_TIMEOUT_MS || 240000)),
  });
  if (!response.ok) {
    const error = new Error(`OpenAI Script revision failed: ${response.status} ${await response.text()}`);
    error.status = response.status;
    throw error;
  }
  const rawResponse = await response.json();
  try {
    return {rawResponse, proposed: parseResponse(rawResponse)};
  } catch (error) {
    throw asValidationError(error, rawResponse);
  }
};
export const runRevision = async (options) => {
  const original = readJson(options.script);
  const critique = readJson(options.critique);
  const storyBrief = readJson(options.storyBrief);
  const groundingReport = readJson(options.groundingReport);
  const rankedStories = readJson(options.rankedStories);
  const runId = options.llmRunId || `script-revision-${Date.now()}`;
  const promptInput = buildRevisionPromptInput({
    script: original,
    critique,
    storyBrief,
    groundingReport,
    rankedStories,
  });
  const attempts = [];
  let result;
  let revised;
  try {
    if (options.responseFile) {
      const rawResponse = readJson(options.responseFile);
      try {
        result = {rawResponse, proposed: parseResponse(rawResponse)};
        revised = normalizeAndApplyRevision({
          original,
          proposed: result.proposed,
          critique,
        });
      } catch (error) {
        const normalizedError = asValidationError(error, rawResponse);
        attempts.push({
          attempt: 1,
          rawResponse,
          validationErrors: normalizedError.validationErrors,
          error: normalizedError.message,
        });
        throw normalizedError;
      }
    } else {
      const retried = await withLlmRetries(
        async ({previousValidationErrors}) => {
          const current = await callOpenAI({
            model: options.model,
            script: original,
            critique,
            storyBrief,
            groundingReport,
            rankedStories,
            previousValidationErrors,
          });
          try {
            return {
              current,
              revised: normalizeAndApplyRevision({
                original,
                proposed: parseResponse(current.proposed),
                critique,
              }),
            };
          } catch (error) {
            error.validationErrors = [error.message];
            error.rawResponse = current.rawResponse;
            if (error.name !== "SourceLockViolationError") {
              error.name = "SchemaValidationError";
            }
            throw error;
          }
        },
        {
          maxRetries: 2,
          onAttemptFailure: ({attempt, error, previousValidationErrors}) => {
            attempts.push({
              attempt: attempt + 1,
              rawResponse: error.rawResponse || null,
              validationErrors: previousValidationErrors,
              error: error.message,
            });
          },
        },
      );
      result = retried.current;
      revised = retried.revised;
    }
  } catch (error) {
    writeLlmFailureArtifacts({
      root: options.llmRunRoot,
      runId,
      agent: "script_critic",
      itemId: `${original.script_id}_revision_${options.round}`,
      model: options.model,
      promptInput,
      attempts,
      finalError: error instanceof Error ? error.message : String(error),
    });
    throw error;
  }
  writeJson(options.output, revised);
  if (options.llmRunId || !options.responseFile) {
    writeLlmRunArtifact({
      root: options.llmRunRoot,
      runId,
      agent: "script_critic",
      itemId: `${original.script_id}_revision_${options.round}`,
      model: options.model,
      promptInput,
      rawResponse: result.rawResponse,
      normalizedOutput: revised,
      validation: {ok: true, errors: []},
    });
  }
  return revised;
};
const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  await runRevision(options);
  console.log(`Revised targeted ScriptDraft sections: ${options.output}`);
};
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    await main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
