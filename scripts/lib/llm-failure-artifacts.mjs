import {mkdirSync, writeFileSync} from "node:fs";
import path from "node:path";

const safeSegment = (value) =>
  String(value || "unknown")
    .replace(/[^A-Za-z0-9_.-]+/g, "-")
    .replace(/^[.-]+|[.-]+$/g, "") || "unknown";

const writeJson = (filePath, value) => {
  mkdirSync(path.dirname(filePath), {recursive: true});
  writeFileSync(filePath, `${JSON.stringify(value, null, 2)}\n`, "utf-8");
};

export const writeLlmFailureArtifacts = ({
  root,
  runId,
  agent,
  itemId,
  model,
  promptInput,
  attempts = [],
  finalError,
}) => {
  const directory = path.resolve(root, safeSegment(runId), safeSegment(agent));
  const baseName = safeSegment(itemId);
  const attemptPaths = attempts.map((attempt, index) => {
    const attemptPath = path.join(directory, `${baseName}-attempt-${index + 1}.json`);
    writeJson(attemptPath, {
      schema_version: 1,
      run_id: runId,
      agent,
      item_id: itemId,
      attempt: attempt.attempt ?? index + 1,
      model,
      prompt_input: promptInput,
      raw_response: attempt.rawResponse ?? null,
      validation_errors: attempt.validationErrors || [],
      error: attempt.error || null,
      status: "failed",
    });
    return attemptPath;
  });
  const summaryPath = path.join(directory, `${baseName}-failure-summary.json`);
  writeJson(summaryPath, {
    schema_version: 1,
    run_id: runId,
    agent,
    item_id: itemId,
    model,
    status: "failed",
    attempt_count: attempts.length,
    final_error: finalError,
    attempt_paths: attemptPaths,
  });
  return {attemptPaths, summaryPath};
};
