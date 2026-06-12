import {spawnSync} from "node:child_process";
import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import "./lib/load-env.mjs";
import {runRevision} from "./revise-script-draft-llm.mjs";

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const scriptPath = (name) => path.join(SCRIPT_DIR, name);
const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));
const writeJson = (filePath, value) => {
  const resolved = path.resolve(filePath);
  mkdirSync(path.dirname(resolved), {recursive: true});
  writeFileSync(resolved, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
};

const appendOption = (args, name, value) => {
  if (value) args.push(name, value);
  return args;
};

export const PROFESSIONAL_SCRIPT_PIPELINE = [
  "plan-narrative",
  "generate-script",
  "critique-script",
  "eval-script",
];

export const buildProfessionalScriptCommands = ({
  runId = `professional-script-${Date.now()}`,
  storyBrief = "data/story-briefs/latest.json",
  groundingReport = "data/grounding-reports/latest.json",
  rankedStories = "data/ranked-stories/latest.json",
  narrativeOutline = "data/narrative-outlines/latest.json",
  script = "data/script-drafts/latest.json",
  critique = "data/script-critiques/latest.json",
  reviewHistory = "data/script-critiques/history.json",
  evaluation = "data/script-evals/latest.json",
  plannerResponseFile = null,
  scriptResponseFile = null,
  critiqueResponseFiles = null,
  revisionResponseFiles = null,
  evalResponseFile = null,
  skipReview = false,
} = {}) => {
  const commands = [
    {
      name: "plan-narrative",
      script: scriptPath("generate-narrative-outline-llm.mjs"),
      args: appendOption(
        [
          "--story-brief",
          storyBrief,
          "--ranked-stories",
          rankedStories,
          "--output",
          narrativeOutline,
          "--llm-run-id",
          runId,
        ],
        "--response-file",
        plannerResponseFile,
      ),
    },
    {
      name: "generate-script",
      script: scriptPath("generate-script-draft-llm.mjs"),
      args: appendOption(
        [
          "--input",
          rankedStories,
          "--story-brief",
          storyBrief,
          "--grounding-report",
          groundingReport,
          "--narrative-outline",
          narrativeOutline,
          "--output",
          script,
          "--llm-run-id",
          runId,
        ],
        "--response-file",
        scriptResponseFile,
      ),
    },
  ];

  if (!skipReview) {
    const reviewArgs = [
      "--script",
      script,
      "--story-brief",
      storyBrief,
      "--grounding-report",
      groundingReport,
      "--ranked-stories",
      rankedStories,
      "--output",
      script,
      "--critique-output",
      critique,
      "--history-output",
      reviewHistory,
      "--llm-run-id",
      runId,
    ];
    appendOption(reviewArgs, "--critique-response-files", critiqueResponseFiles);
    appendOption(reviewArgs, "--revision-response-files", revisionResponseFiles);
    commands.push({name: "critique-script", script: scriptPath("run-script-review-loop.mjs"), args: reviewArgs});
  }

  commands.push({
    name: "eval-script",
    script: scriptPath("generate-professional-script-eval-llm.mjs"),
    args: appendOption(
      ["--script", script, "--output", evaluation, "--llm-run-id", runId],
      "--response-file",
      evalResponseFile,
    ),
  });
  return commands;
};

export const applyFinalEvalStatus = (script, evaluation) => ({
  ...script,
  manual_review_required: evaluation?.status !== "pass" || evaluation?.manual_review_required === true,
  manual_review_reasons:
    evaluation?.status === "pass" && evaluation?.manual_review_required !== true
      ? []
      : [...new Set(evaluation?.manual_review_reasons || evaluation?.revision_instructions || [])],
});

export const professionalEvalToRevisionCritique = (evaluation) => {
  const reasons = [
    ...(evaluation?.revision_instructions || []),
    ...(evaluation?.manual_review_reasons || []),
    ...(evaluation?.hard_gate_errors || []),
  ].filter(Boolean);
  const findings = (reasons.length > 0 ? reasons : ["Improve the professional script before render."]).map(
    (reason, index) => ({
      finding_id: `final_eval_${index + 1}`,
      section_id: null,
      category: "structure",
      severity: "must_fix",
      evidence: "Professional Script Eval did not pass.",
      instruction: reason,
      must_fix: true,
    }),
  );
  return {
    schema_version: "1",
    critique_id: "professional_eval_final_revision",
    script_id: evaluation?.script_id || "script_professional_latest",
    status: "revision_required",
    round: 2,
    hard_gates: {grounding: true, citation_coverage: true},
    scores: {
      hook_quality: 70,
      specificity: 70,
      clarity: 70,
      structure: 70,
      pacing: 70,
      repetition: 70,
      weighted_total: 70,
    },
    findings,
    summary: "Professional Script Eval requested one final revision before render.",
    validation: {ok: false, errors: reasons},
  };
};

const parseArgs = (argv) => {
  const options = {};
  const mappings = {
    "--run-id": "runId",
    "--story-brief": "storyBrief",
    "--grounding-report": "groundingReport",
    "--ranked-stories": "rankedStories",
    "--narrative-outline": "narrativeOutline",
    "--script": "script",
    "--critique": "critique",
    "--review-history": "reviewHistory",
    "--evaluation": "evaluation",
    "--planner-response-file": "plannerResponseFile",
    "--script-response-file": "scriptResponseFile",
    "--critique-response-files": "critiqueResponseFiles",
    "--revision-response-files": "revisionResponseFiles",
    "--eval-response-file": "evalResponseFile",
    "--final-revision-response-file": "finalRevisionResponseFile",
  };
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === "--skip-review") {
      options.skipReview = true;
    } else if (argv[index] === "--skip-final-revision") {
      options.skipFinalRevision = true;
    } else if (mappings[argv[index]]) {
      options[mappings[argv[index]]] = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${argv[index]}`);
    }
  }
  return options;
};

export const runProfessionalScriptPipeline = async (options = {}) => {
  const commands = buildProfessionalScriptCommands(options);
  for (const [index, command] of commands.entries()) {
    const percent = Math.round((index / commands.length) * 100);
    console.log(`[professional-script] ${percent}% ${command.name}`);
    const result = spawnSync(process.execPath, [command.script, ...command.args], {
      cwd: process.cwd(),
      env: process.env,
      encoding: "utf-8",
      stdio: "inherit",
      timeout: 10 * 60 * 1000,
    });
    if (result.error) throw result.error;
    if (result.status !== 0) throw new Error(`Professional Script Pipeline failed at ${command.name}`);
  }

  const scriptFile = options.script || "data/script-drafts/latest.json";
  const evaluationFile = options.evaluation || "data/script-evals/latest.json";
  let evaluation = readJson(evaluationFile);
  if (evaluation.status !== "pass" && !options.skipFinalRevision) {
    console.log("[professional-script] final revision requested by Professional Script Eval");
    const finalCritique = professionalEvalToRevisionCritique(evaluation);
    const finalCritiquePath = path.resolve(path.dirname(evaluationFile), "final-revision-critique.json");
    writeJson(finalCritiquePath, finalCritique);
    const finalRevisionPath = path.resolve(path.dirname(scriptFile), "final-revision.json");
    const revised = await runRevision({
      script: scriptFile,
      critique: finalCritiquePath,
      output: finalRevisionPath,
      responseFile: options.finalRevisionResponseFile || null,
      round: 3,
      model: process.env.SCRIPT_WRITER_MODEL || process.env.OPENAI_MODEL || "gpt-4o-mini",
      llmRunRoot: options.llmRunRoot || "data/llm-runs",
      llmRunId: options.runId || `professional-script-${Date.now()}`,
      storyBrief: options.storyBrief || "data/story-briefs/latest.json",
      groundingReport: options.groundingReport || "data/grounding-reports/latest.json",
      rankedStories: options.rankedStories || "data/ranked-stories/latest.json",
    });
    writeJson(scriptFile, revised);
    const evalCommand = buildProfessionalScriptCommands({...options, skipReview: true}).at(-1);
    const result = spawnSync(process.execPath, [evalCommand.script, ...evalCommand.args], {
      cwd: process.cwd(),
      env: process.env,
      encoding: "utf-8",
      stdio: "inherit",
      timeout: 10 * 60 * 1000,
    });
    if (result.error) throw result.error;
    if (result.status !== 0) throw new Error("Professional Script Pipeline failed at final eval-script");
    evaluation = readJson(evaluationFile);
  }
  const finalScript = applyFinalEvalStatus(readJson(scriptFile), evaluation);
  writeJson(scriptFile, finalScript);
  console.log(
    `[professional-script] 100% complete; manual_review_required=${finalScript.manual_review_required}`,
  );
  return finalScript;
};

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    await runProfessionalScriptPipeline(parseArgs(process.argv.slice(2)));
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
