import {spawnSync} from "node:child_process";
import {mkdirSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync} from "node:fs";
import path from "node:path";

export const DEFAULT_LLM_RUN_ROOT = "data/llm-runs";
export const DEFAULT_LLM_RUN_RETENTION_DAYS = 14;

const safeSegment = (value) => {
  const segment = String(value || "")
    .trim()
    .replace(/[^A-Za-z0-9_.-]+/g, "-")
    .replace(/^[.-]+|[.-]+$/g, "");
  return segment || "unknown";
};

export const artifactPathFor = ({root = DEFAULT_LLM_RUN_ROOT, runId, agent, itemId}) =>
  path.resolve(root, safeSegment(runId), safeSegment(agent), `${safeSegment(itemId)}.json`);

export const writeLlmRunArtifact = ({
  root = DEFAULT_LLM_RUN_ROOT,
  runId,
  agent,
  itemId,
  model,
  promptInput,
  rawResponse,
  normalizedOutput = null,
  validation = {ok: true, errors: []},
  latencyMs = null,
  usage = {},
  costEstimateUsd = null,
  createdAt = new Date().toISOString(),
}) => {
  const artifactPath = artifactPathFor({root, runId, agent, itemId});
  const artifact = {
    schema_version: 1,
    run_id: runId,
    agent,
    item_id: itemId,
    created_at: createdAt,
    model,
    prompt_input: promptInput,
    raw_response: rawResponse,
    normalized_output: normalizedOutput,
    validation,
    latency_ms: latencyMs,
    usage,
    cost_estimate_usd: costEstimateUsd,
  };

  mkdirSync(path.dirname(artifactPath), {recursive: true});
  writeFileSync(artifactPath, `${JSON.stringify(artifact, null, 2)}\n`, "utf-8");
  return artifactPath;
};

export const listLlmRunArtifacts = (root = DEFAULT_LLM_RUN_ROOT) => {
  const artifacts = [];

  const walk = (directory) => {
    let entries;
    try {
      entries = readdirSync(directory, {withFileTypes: true});
    } catch {
      return;
    }

    for (const entry of entries) {
      const entryPath = path.join(directory, entry.name);
      if (entry.isDirectory()) {
        walk(entryPath);
      } else if (entry.isFile() && entry.name.endsWith(".json")) {
        artifacts.push(entryPath);
      }
    }
  };

  walk(path.resolve(root));
  return artifacts;
};

export const createdAtMsForArtifact = (artifactPath) => {
  try {
    const artifact = readLlmArtifact(artifactPath);
    if (typeof artifact.created_at === "string" && artifact.created_at.trim()) {
      const parsed = Date.parse(artifact.created_at);
      if (Number.isFinite(parsed)) {
        return parsed;
      }
    }
  } catch {
    // Fall back to filesystem mtime for malformed debug artifacts.
  }
  return statSync(artifactPath).mtimeMs;
};

export const latestLlmRunArtifact = (root = DEFAULT_LLM_RUN_ROOT) => {
  const artifacts = listLlmRunArtifacts(root);
  if (artifacts.length === 0) {
    return null;
  }
  return artifacts.sort((left, right) => createdAtMsForArtifact(right) - createdAtMsForArtifact(left))[0];
};

export const readLlmArtifact = (artifactPath) => JSON.parse(readFileSync(artifactPath, "utf-8"));

export const removeArtifact = (artifactPath) => {
  rmSync(artifactPath, {force: true});
};

const pythonExecutable = () => process.env.PYTHON || (process.platform === "win32" ? "venv\\Scripts\\python.exe" : "python");

export const recordLlmRunManifest = ({database, artifactPath}) => {
  if (!database) {
    return;
  }
  const result = spawnSync(
    pythonExecutable(),
    ["scripts/record_llm_run_manifest.py", "--database", database, "--artifact", artifactPath],
    {encoding: "utf-8"},
  );
  if (result.status !== 0) {
    throw new Error(result.stderr || result.stdout || "Failed to record LLM run manifest");
  }
};
