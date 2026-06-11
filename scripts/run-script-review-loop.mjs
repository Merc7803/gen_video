import {copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {fileURLToPath} from "node:url";
import {runCritique} from "./generate-script-critique-llm.mjs";
import {runRevision} from "./revise-script-draft-llm.mjs";

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));
const writeJson = (filePath, value) => {
  const resolved = path.resolve(filePath);
  mkdirSync(path.dirname(resolved), {recursive: true});
  writeFileSync(resolved, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
};
const parseArgs = (argv) => {
  const options = {
    script: "data/script-drafts/latest.json",
    storyBrief: "data/story-briefs/latest.json",
    groundingReport: "data/grounding-reports/latest.json",
    rankedStories: "data/ranked-stories/latest.json",
    output: "data/script-drafts/approved.json",
    critiqueOutput: "data/script-critiques/latest.json",
    historyOutput: "data/script-critiques/history.json",
    llmRunRoot: "data/llm-runs",
    llmRunId: `script-review-${Date.now()}`,
    critiqueResponseFiles: [],
    revisionResponseFiles: [],
  };
  const mappings = {"--script": "script", "--story-brief": "storyBrief", "--grounding-report": "groundingReport", "--ranked-stories": "rankedStories", "--output": "output", "--critique-output": "critiqueOutput", "--history-output": "historyOutput", "--llm-run-root": "llmRunRoot", "--llm-run-id": "llmRunId"};
  for (let index = 0; index < argv.length; index += 1) {
    if (argv[index] === "--critique-response-files") {
      options.critiqueResponseFiles = argv[index + 1].split(",").filter(Boolean);
      index += 1;
    } else if (argv[index] === "--revision-response-files") {
      options.revisionResponseFiles = argv[index + 1].split(",").filter(Boolean);
      index += 1;
    } else if (mappings[argv[index]]) {
      options[mappings[argv[index]]] = argv[index + 1];
      index += 1;
    } else throw new Error(`Unknown argument: ${argv[index]}`);
  }
  return options;
};

const hasHardGateFailure = (critique) =>
  critique?.hard_gates?.grounding !== true || critique?.hard_gates?.citation_coverage !== true;

const main = async () => {
  const options = parseArgs(process.argv.slice(2));
  const workingScript = path.resolve(path.dirname(options.historyOutput), "working-script.json");
  mkdirSync(path.dirname(workingScript), {recursive: true});
  copyFileSync(path.resolve(options.script), workingScript);
  const history = {run_id: options.llmRunId, critiques: [], revisions: []};
  let latestCritique;

  for (let round = 0; round <= 2; round += 1) {
    const roundCritiquePath = path.resolve(path.dirname(options.historyOutput), `critique-round-${round}.json`);
    try {
      latestCritique = await runCritique({
        script: workingScript,
        storyBrief: options.storyBrief,
        groundingReport: options.groundingReport,
        rankedStories: options.rankedStories,
        output: roundCritiquePath,
        responseFile: options.critiqueResponseFiles[round] || null,
        round,
        model: process.env.SCRIPT_CRITIC_MODEL || process.env.OPENAI_MODEL || "gpt-4o-mini",
        llmRunRoot: options.llmRunRoot,
        llmRunId: options.llmRunId,
      });
    } catch (error) {
      if (!existsSync(roundCritiquePath)) {
        history.technical_failure = {
          round,
          error: error instanceof Error ? error.message : String(error),
        };
        writeJson(options.historyOutput, history);
        throw new Error(`Script review stopped after technical failure: ${history.technical_failure.error}`);
      }
      latestCritique = readJson(roundCritiquePath);
    }
    history.critiques.push(latestCritique);
    if (hasHardGateFailure(latestCritique)) {
      writeJson(options.critiqueOutput, latestCritique);
      writeJson(options.historyOutput, history);
      throw new Error("Script review failed hard gate validation");
    }
    if (latestCritique.status === "pass") {
      copyFileSync(workingScript, path.resolve(options.output));
      writeJson(options.critiqueOutput, latestCritique);
      writeJson(options.historyOutput, history);
      console.log(`Script review passed after ${round} revision round(s): ${options.output}`);
      return;
    }
    if (round === 2) break;
    const revisionOutput = path.resolve(path.dirname(options.historyOutput), `revision-round-${round + 1}.json`);
    const revised = await runRevision({
      script: workingScript,
      critique: roundCritiquePath,
      output: revisionOutput,
      responseFile: options.revisionResponseFiles[round] || null,
      round: round + 1,
      model: process.env.SCRIPT_WRITER_MODEL || process.env.OPENAI_MODEL || "gpt-4o-mini",
      llmRunRoot: options.llmRunRoot,
      llmRunId: options.llmRunId,
      storyBrief: options.storyBrief,
      groundingReport: options.groundingReport,
      rankedStories: options.rankedStories,
    });
    history.revisions.push(revised);
    copyFileSync(revisionOutput, workingScript);
  }

  latestCritique = {...latestCritique, status: "manual_review_required", validation: {...latestCritique.validation, ok: false}};
  writeJson(options.critiqueOutput, latestCritique);
  writeJson(options.historyOutput, history);
  copyFileSync(workingScript, path.resolve(options.script));
  copyFileSync(workingScript, path.resolve(options.output));
  console.warn("Script review stopped after two revision rounds; manual review required");
};

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    await main();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exitCode = 1;
  }
}
