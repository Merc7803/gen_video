import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import Ajv2020 from "ajv/dist/2020.js";
import "./lib/load-env.mjs";
import {applyProfessionalEvalPolicy, evaluateEditorialQuality} from "./lib/professional-script-policy.mjs";
import {
  fetchWithTimeout,
  parsePositiveInteger,
  parseTimeoutMs,
  readResponseJsonWithLimit,
} from "./lib/fetch-with-timeout.mjs";
import {writeLlmRunArtifact} from "./lib/llm-run-store.mjs";
import {withLlmRetries} from "./lib/llm-retry-policy.mjs";

const OPENAI_RESPONSES_URL = "https://api.openai.com/v1/responses";
const SCHEMA = JSON.parse(readFileSync(new URL("../schemas/v1/professional-script-eval.schema.json", import.meta.url), "utf-8"));
const validateSchema = new Ajv2020({allErrors: true, strict: true}).compile(SCHEMA);
export const SCRIPT_EVAL_MODEL =
  process.env.SCRIPT_EVAL_MODEL || process.env.OPENAI_MODEL || "gpt-4o-mini";
const SCRIPT_EVAL_TIMEOUT_MS = parseTimeoutMs(
  process.env.SCRIPT_EVAL_TIMEOUT_MS,
  120000,
  "Professional Script Eval",
);
const SCRIPT_EVAL_RESPONSE_LIMIT_BYTES = parsePositiveInteger(
  process.env.SCRIPT_EVAL_RESPONSE_LIMIT_BYTES,
  1024 * 1024,
  "Professional Script Eval response limit",
);
const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));
const writeJson = (filePath, value) => {
  const resolved = path.resolve(filePath);
  mkdirSync(path.dirname(resolved), {recursive: true});
  writeFileSync(resolved, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
};
const cleanText = (value, fallback = "", maxLength = 1000) => {
  const text = typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
  return (text || fallback).slice(0, maxLength);
};
const cleanId = (value, fallback) => {
  const normalized = String(value || fallback || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "_")
    .replace(/^_+|_+$/g, "");
  return normalized || fallback;
};
const toStringArray = (value) => {
  if (Array.isArray(value)) return value.map((item) => cleanText(item)).filter(Boolean);
  const text = cleanText(value);
  return text ? [text] : [];
};
const clampScore = (value, fallback = 7) => {
  const number = Number(value);
  if (!Number.isFinite(number)) return fallback;
  return Math.min(10, Math.max(0, number));
};
const scoreFrom = (scores, names, fallback = 7) => {
  for (const name of names) {
    if (scores?.[name] !== undefined) return clampScore(scores[name], fallback);
  }
  return fallback;
};
const normalizeStatus = (value, manualReviewRequired) => {
  const status = String(value || "").toLowerCase().replace(/[^a-z_]+/g, "_");
  if (status === "pass" || status === "passed" || status === "ok") return "pass";
  if (status === "manual_review_required" || manualReviewRequired === true) return "manual_review_required";
  return "revision_required";
};
const normalizeProfessionalScriptEval = (value, script) => {
  const scores = value?.scores || {};
  const scriptId = cleanId(value?.script_id ?? value?.scriptId, script?.script_id || "script_professional_latest");
  const revisionInstructions = [
    ...toStringArray(value?.revision_instructions ?? value?.revisionInstructions),
    ...toStringArray(value?.recommendations),
  ];
  const manualReviewReasons = [
    ...toStringArray(value?.manual_review_reasons ?? value?.manualReviewReasons),
    ...toStringArray(value?.manual_review_reason ?? value?.manualReviewReason),
  ];
  const status = normalizeStatus(value?.status ?? value?.overall_status ?? value?.verdict, value?.manual_review_required);
  return {
    schema_version: "1",
    eval_id: cleanId(value?.eval_id ?? value?.evalId, `eval_${scriptId}`),
    script_id: scriptId,
    status,
    scores: {
      narrative_coherence: scoreFrom(scores, ["narrative_coherence", "narrative", "coherence"]),
      grounding: scoreFrom(scores, ["grounding", "source_grounding"]),
      citation_coverage: scoreFrom(scores, ["citation_coverage", "citations", "citation"]),
      transition_quality: scoreFrom(scores, ["transition_quality", "transitions", "transition"]),
      specificity: scoreFrom(scores, ["specificity", "specific"]),
      clarity: scoreFrom(scores, ["clarity"]),
      pacing: scoreFrom(scores, ["pacing"]),
      voice_consistency: scoreFrom(scores, ["voice_consistency", "voice", "tone_consistency"]),
      professional_tone: scoreFrom(scores, ["professional_tone", "tone", "professionalism"]),
    },
    hard_gate_errors: toStringArray(value?.hard_gate_errors ?? value?.hardGateErrors),
    revision_instructions: revisionInstructions,
    manual_review_required: value?.manual_review_required === true || status === "manual_review_required",
    manual_review_reasons: manualReviewReasons,
  };
};
const parseResponse = (raw) => {
  if (raw?.scores) return raw;
  if (raw?.professional_script_eval) return raw.professional_script_eval;
  if (raw?.evaluation) return raw.evaluation;
  if (raw?.script_eval) return raw.script_eval;
  if (typeof raw?.output_text === "string") return JSON.parse(raw.output_text);
  for (const item of raw?.output || []) for (const content of item.content || []) if (content.text) return JSON.parse(content.text);
  throw new Error("Professional Script Eval response did not contain JSON");
};
const callOpenAI = async ({model, script}) => {
  if (!process.env.OPENAI_API_KEY) throw new Error("OPENAI_API_KEY is required for Professional Script Eval Agent");
  const response = await fetchWithTimeout(
    OPENAI_RESPONSES_URL,
    {
      method: "POST",
      headers: {Authorization: `Bearer ${process.env.OPENAI_API_KEY}`, "Content-Type": "application/json"},
      body: JSON.stringify({
        model,
        input: [
          {role: "system", content: "Evaluate this Vietnamese AI news script before render. Score narrative coherence, grounding, citation coverage, transitions, specificity, clarity, pacing, voice consistency, and professional tone from 0-10. Return strict JSON only."},
          {role: "user", content: JSON.stringify({script})},
        ],
        text: {format: {type: "json_object"}},
        store: false,
      }),
    },
    {timeoutMs: SCRIPT_EVAL_TIMEOUT_MS, operation: "OpenAI Professional Script Eval request"},
  );
  if (!response.ok) throw new Error(`OpenAI Professional Script Eval request failed: ${response.status} ${await response.text()}`);
  const rawResponse = await readResponseJsonWithLimit(response, {
    limitBytes: SCRIPT_EVAL_RESPONSE_LIMIT_BYTES,
    operation: "OpenAI Professional Script Eval response",
  });
  return {rawResponse, parsedResponse: parseResponse(rawResponse)};
};
const parseArgs = (argv) => {
  const options = {script: "data/script-drafts/latest.json", output: "data/script-evals/latest.json", responseFile: null, model: SCRIPT_EVAL_MODEL, llmRunRoot: "data/llm-runs", llmRunId: null};
  const mappings = {"--script": "script", "--output": "output", "--response-file": "responseFile", "--model": "model", "--llm-run-root": "llmRunRoot", "--llm-run-id": "llmRunId"};
  for (let index = 0; index < argv.length; index += 1) {
    if (!mappings[argv[index]]) throw new Error(`Unknown argument: ${argv[index]}`);
    options[mappings[argv[index]]] = argv[index + 1];
    index += 1;
  }
  return options;
};
export const runProfessionalScriptEval = async (options) => {
  const script = readJson(options.script);
  const result = options.responseFile
    ? {rawResponse: readJson(options.responseFile), parsedResponse: parseResponse(readJson(options.responseFile))}
    : await withLlmRetries(() => callOpenAI({model: options.model, script}));
  const deterministic = evaluateEditorialQuality(script);
  const normalized = normalizeProfessionalScriptEval(result.parsedResponse, script);
  const evaluated = applyProfessionalEvalPolicy({
    ...normalized,
    hard_gate_errors: [...(normalized.hard_gate_errors || []), ...deterministic.errors],
  });
  if (!validateSchema(evaluated)) {
    throw new Error(`ProfessionalScriptEval validation failed:\n${validateSchema.errors.map((error) => `${error.instancePath || "(root)"} ${error.message}`).join("\n")}`);
  }
  writeJson(options.output, evaluated);
  if (options.llmRunId || !options.responseFile) {
    writeLlmRunArtifact({
      root: options.llmRunRoot,
      runId: options.llmRunId || `script-eval-${Date.now()}`,
      agent: "professional_script_eval",
      itemId: evaluated.eval_id,
      model: options.model,
      promptInput: {script},
      rawResponse: result.rawResponse,
      normalizedOutput: evaluated,
      validation: {ok: evaluated.status === "pass", errors: evaluated.manual_review_reasons},
      usage: result.rawResponse.usage || {},
    });
  }
  return evaluated;
};
const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const result = await runProfessionalScriptEval(options);
  console.log(`Professional Script Eval ${result.status}: ${options.output}`);
};
if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    await main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
