import {readFileSync} from "node:fs";
import Ajv2020 from "ajv/dist/2020.js";
import addFormats from "ajv-formats";
import {validateClaimGrounding} from "./claim-grounding-policy.mjs";
import {applyDeterministicScoring} from "./critic-scoring-policy.mjs";
import {assertGroundingReport} from "./grounding-validation.mjs";
import {withLlmRetries} from "./llm-retry-policy.mjs";

const critiqueSchema = JSON.parse(
  readFileSync(new URL("../../schemas/v1/script-critique.schema.json", import.meta.url), "utf-8"),
);
const scriptDraftSchema = JSON.parse(
  readFileSync(new URL("../../schemas/v1/script-draft.schema.json", import.meta.url), "utf-8"),
);
const ajv = new Ajv2020({allErrors: true, strict: true});
addFormats(ajv);
const validateCritique = ajv.compile(critiqueSchema);
const validateScript = ajv.compile(scriptDraftSchema);

const errorLines = (errors = []) =>
  errors.map((error) => `${error.instancePath || error.params?.missingProperty || "(root)"}: ${error.message}`);

export const validateScriptCritiqueSchema = (critique) => {
  if (validateCritique(critique)) return;
  throw new Error(`ScriptCritique schema validation failed:\n${errorLines(validateCritique.errors).map((line) => `- ${line}`).join("\n")}`);
};

export const validateScriptDraftSchema = (script) => {
  if (validateScript(script)) return;
  throw new Error(`ScriptDraft schema validation failed:\n${errorLines(validateScript.errors).map((line) => `- ${line}`).join("\n")}`);
};

const normalizedText = (value) =>
  String(value || "")
    .toLowerCase()
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^\p{L}\p{N}\s]/gu, " ")
    .replace(/\s+/g, " ")
    .trim();

export class SourceLockViolationError extends Error {
  constructor(message) {
    super(message);
    this.name = "SourceLockViolationError";
  }
}

export const deterministicScriptChecks = ({script, storyBrief, groundingReport, rankedStories}) => {
  const findings = [];
  assertGroundingReport({storyBrief, rankedStories, report: groundingReport});
  const claimGrounding = validateClaimGrounding({script, storyBrief, groundingReport});
  findings.push(...claimGrounding.findings);
  const allowedUrls = new Set(
    (rankedStories?.stories || []).map((story) => String(story.url || "").trim()).filter(Boolean),
  );
  const briefCitationUrls = new Set(
    (storyBrief?.citations || []).map((citation) => String(citation.url || "").trim()).filter(Boolean),
  );
  const validUrls = new Set([...allowedUrls, ...briefCitationUrls]);

  for (const section of script?.sections || []) {
    const citations = Array.isArray(section.citations) ? section.citations : [];
    if (citations.length === 0) {
      findings.push({
        finding_id: `citation_${section.section_id || "missing"}`,
        section_id: section.section_id || "missing_section",
        category: "citation_coverage",
        severity: "critical",
        message: "Factual section has no citation.",
        source_evidence: [],
        suggested_revision: "Add a valid citation from the top ranked article.",
        must_fix: true,
      });
    }
    for (const citation of citations) {
      if (validUrls.size > 0 && !validUrls.has(String(citation.url || "").trim())) {
        findings.push({
          finding_id: `outside_source_${section.section_id || "missing"}`,
          section_id: section.section_id || "missing_section",
          category: "grounding",
          severity: "critical",
          message: "Citation is not present in the top ranked article or StoryBrief.",
          source_evidence: [],
          suggested_revision: "Use only citations from the top ranked article.",
          must_fix: true,
        });
      }
    }
  }

  const seen = new Map();
  for (const section of script?.sections || []) {
    const text = normalizedText(section.narration);
    if (text && seen.has(text)) {
      findings.push({
        finding_id: `repeat_${section.section_id || "missing"}`,
        section_id: section.section_id || "missing_section",
        category: "repetition",
        severity: "error",
        message: `Narration duplicates ${seen.get(text)}.`,
        source_evidence: [],
        suggested_revision: "Remove the repeated idea or replace it with a distinct sourced detail.",
        must_fix: true,
      });
    } else if (text) {
      seen.set(text, section.section_id);
    }
  }

  const groundingValid =
    groundingReport?.status === "valid" &&
    groundingReport?.validation?.all_pairs_supported === true;
  return {
    findings,
    hardGates: {
      grounding:
        groundingValid &&
        claimGrounding.ok &&
        !findings.some((finding) => finding.category === "grounding"),
      citation_coverage: !findings.some((finding) => finding.category === "citation_coverage"),
    },
  };
};

const SCORE_KEYS = [
  "hook_quality",
  "specificity",
  "clarity",
  "structure",
  "pacing",
  "repetition",
  "weighted_total",
];

const safeId = (value) =>
  String(value || "unknown")
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, "_")
    .replace(/^[_-]+|[_-]+$/g, "") || "unknown";

const gateValue = (value) => value === true || value === "valid" || value === "pass";

const sectionIdForCategory = (script, category) => {
  const sections = Array.isArray(script?.sections) ? script.sections : [];
  const firstSectionId = sections[0]?.section_id || "missing_section";
  if (category === "hook_quality") {
    return sections.find((section) => section.section_type === "hook")?.section_id || firstSectionId;
  }
  if (["clarity", "pacing"].includes(category)) {
    return [...sections].sort(
      (left, right) => String(right.narration || "").length - String(left.narration || "").length,
    )[0]?.section_id || firstSectionId;
  }
  return sections.find((section) => section.section_type !== "hook")?.section_id || firstSectionId;
};

const GLOBAL_REVISION_CATEGORIES = new Set(["clarity", "structure", "repetition"]);

export const isHolisticRevision = (critique) =>
  (critique?.findings || []).some(
    (finding) => finding.must_fix && GLOBAL_REVISION_CATEGORIES.has(finding.category),
  );

export const revisionTargetSectionIds = ({script, critique}) => {
  const sections = Array.isArray(script?.sections) ? script.sections : [];
  const mustFixFindings = (critique?.findings || []).filter((finding) => finding.must_fix);
  if (isHolisticRevision(critique)) {
    return sections.map((section) => section.section_id);
  }
  return [...new Set(mustFixFindings.map((finding) => finding.section_id).filter(Boolean))];
};

const categoryForErrorNote = (note) => {
  const text = normalizedText(note);
  if (text.includes("hook") || text.includes("lead in")) return "hook_quality";
  if (text.includes("repeat") || text.includes("redundan")) return "repetition";
  if (text.includes("pacing") || text.includes("longer") || text.includes("engagement")) return "pacing";
  if (text.includes("clar") || text.includes("jargon") || text.includes("simplif")) return "clarity";
  if (text.includes("structur") || text.includes("transition")) return "structure";
  return "specificity";
};

export const normalizeCritiqueResponse = ({critique, script, round = 0}) => {
  const unwrapped = critique?.scriptCritique || critique?.script_critique || critique;
  const rawScores =
    unwrapped?.scores ||
    Object.fromEntries(
      SCORE_KEYS.filter((key) => unwrapped?.[key] !== undefined).map((key) => [key, unwrapped[key]]),
    );
  const scores = {
    ...rawScores,
    weighted_total: rawScores.weighted_total ?? unwrapped?.total_score,
  };
  const validation = unwrapped?.validation || {};
  const groundingGate = validation.grounding ?? validation.grounding_coverage;
  const citationGate =
    validation.citation_coverage ?? validation.citations ?? validation.citationCoverage;
  const hardGates = unwrapped?.hard_gates || unwrapped?.gates || {
    grounding: groundingGate === undefined ? true : gateValue(groundingGate),
    citation_coverage: citationGate === undefined ? true : gateValue(citationGate),
  };
  const comments = unwrapped?.comments && typeof unwrapped.comments === "object" ? unwrapped.comments : {};
  const commentFindings = Object.entries(comments)
    .filter(([category, message]) => SCORE_KEYS.includes(category) && category !== "weighted_total" && String(message).trim())
    .filter(([category]) => Number(scores[category] ?? 100) < 80)
    .map(([category, message]) => ({
      finding_id: `llm_comment_${safeId(category)}`,
      section_id: sectionIdForCategory(script, category),
      category,
      severity: "error",
      message: String(message),
      source_evidence: [],
      suggested_revision: `Revise the script to improve ${String(category).replaceAll("_", " ")}.`,
      must_fix: true,
    }));
  const noteFindings = (Array.isArray(unwrapped?.error_notes) ? unwrapped.error_notes : [])
    .filter((note) => String(note).trim())
    .map((note, index) => {
      const category = categoryForErrorNote(note);
      return {
        finding_id: `llm_error_note_${index + 1}`,
        section_id: sectionIdForCategory(script, category),
        category,
        severity: "error",
        message: String(note),
        source_evidence: [],
        suggested_revision: `Revise the targeted section to improve ${category.replaceAll("_", " ")}.`,
        must_fix: true,
      };
    });
  const scoreFindings = SCORE_KEYS
    .filter((category) => category !== "weighted_total" && Number(scores[category] ?? 100) < 80)
    .map((category) => ({
      finding_id: `llm_low_score_${safeId(category)}`,
      section_id: sectionIdForCategory(script, category),
      category,
      severity: "error",
      message: `Script Critic scored ${category.replaceAll("_", " ")} below the passing threshold.`,
      source_evidence: [],
      suggested_revision: `Revise the targeted section to improve ${category.replaceAll("_", " ")}.`,
      must_fix: true,
    }));
  const generatedFindings = [...commentFindings, ...noteFindings];
  const findings =
    Array.isArray(unwrapped?.findings) && unwrapped.findings.length > 0
      ? unwrapped.findings
      : generatedFindings.length > 0
        ? generatedFindings
        : scoreFindings;

  return {
    schema_version: "1",
    critique_id: unwrapped?.critique_id || `critique_${safeId(script.script_id)}_round_${round}`,
    script_id: unwrapped?.script_id || script.script_id,
    status: unwrapped?.status || "revision_required",
    round,
    hard_gates: hardGates,
    scores,
    findings,
    summary:
      unwrapped?.summary ||
      (findings.length > 0
        ? `Script requires revision for ${findings.map((finding) => finding.category).join(", ")}.`
        : "Script Critic response normalized from LLM output."),
    validation: {
      ok: validation.ok === true,
      errors: Array.isArray(validation.errors) ? validation.errors : [],
    },
  };
};

export const finalizeCritique = ({critique, script, deterministic}) => {
  const normalizedCritique = normalizeCritiqueResponse({critique, script, round: critique?.round || 0});
  const scoredCritique = applyDeterministicScoring(normalizedCritique);
  const findings = [
    ...deterministic.findings,
    ...(Array.isArray(scoredCritique.findings) ? scoredCritique.findings : []),
  ];
  const hardGates = {
    grounding: deterministic.hardGates.grounding && scoredCritique.hard_gates?.grounding === true,
    citation_coverage:
      deterministic.hardGates.citation_coverage && scoredCritique.hard_gates?.citation_coverage === true,
  };
  const hasBlockingFinding = findings.some(
    (finding) => finding.must_fix === true || finding.severity === "critical",
  );
  const passed =
    hardGates.grounding &&
    hardGates.citation_coverage &&
    !hasBlockingFinding &&
    Number(scoredCritique.scores?.weighted_total || 0) >= 80;
  const normalized = {
    ...scoredCritique,
    schema_version: "1",
    script_id: script.script_id,
    hard_gates: hardGates,
    findings,
    status: passed ? "pass" : "revision_required",
    validation: {
      ok: passed,
      errors: passed ? [] : findings.filter((finding) => finding.must_fix).map((finding) => finding.message),
    },
  };
  validateScriptCritiqueSchema(normalized);
  return normalized;
};

export const applyTargetedRevision = ({original, proposed, critique}) => {
  validateScriptDraftSchema(original);
  validateScriptDraftSchema(proposed);
  const mustFixCategories = new Set(
    (critique.findings || []).filter((finding) => finding.must_fix).map((finding) => finding.category),
  );
  const targetIds = new Set(revisionTargetSectionIds({script: original, critique}));
  if (targetIds.size === 0) {
    throw new Error("ScriptCritique contains no must_fix sections");
  }
  const reviseWholeNarrative = isHolisticRevision(critique);
  const proposedById = new Map((proposed.sections || []).map((section) => [section.section_id, section]));
  const sections = reviseWholeNarrative ? original.sections : original.sections.map((section) => {
    if (!targetIds.has(section.section_id)) return section;
    const replacement = proposedById.get(section.section_id);
    if (!replacement) throw new Error(`Revision response is missing targeted section ${section.section_id}`);
    if (replacement.story_id !== section.story_id) {
      throw new SourceLockViolationError(`Revision cannot change story_id for ${section.section_id}`);
    }
    if (replacement.claims_ref.some((claimId) => !section.claims_ref.includes(claimId))) {
      throw new SourceLockViolationError(`Revision cannot add claims_ref for ${section.section_id}`);
    }
    if (JSON.stringify(replacement.citations) !== JSON.stringify(section.citations)) {
      throw new SourceLockViolationError(`Revision cannot change citations for ${section.section_id}`);
    }
    return replacement;
  });
  const reviseHook = reviseWholeNarrative || mustFixCategories.has("hook_quality");
  const revisedSections = reviseWholeNarrative
    ? proposed.sections.map((section) => {
        const locked = original.sections.find((candidate) => candidate.section_id === section.section_id);
        if (!locked) throw new SourceLockViolationError(`Revision cannot add section ${section.section_id}`);
        return section;
      })
    : sections;
  const revised = {
    ...original,
    hook: reviseHook ? proposed.hook : original.hook,
    closing: reviseWholeNarrative ? proposed.closing : original.closing,
    sections: revisedSections,
  };
  validateScriptDraftSchema(revised);
  return revised;
};

export const withTechnicalRetries = async (operation, maxRetries = 2) => {
  return withLlmRetries(({attempt, previousValidationErrors}) => operation(attempt, previousValidationErrors), {
    maxRetries,
  });
};

export const boundedArticleContext = (rankedStories, maxCharacters = 12000) => {
  const story = rankedStories?.stories?.[0] || {};
  return {
    article_id: story.article_id,
    title: story.title,
    url: story.url,
    source_id: story.source_id,
    content_text: String(story.content_text || "").slice(0, maxCharacters),
    matched_evidence: Array.isArray(story.matched_evidence) ? story.matched_evidence.slice(0, 20) : [],
  };
};
