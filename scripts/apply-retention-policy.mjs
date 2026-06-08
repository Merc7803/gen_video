import {spawnSync} from "node:child_process";
import {readdirSync, rmSync, statSync} from "node:fs";
import path from "node:path";
import {createdAtMsForArtifact, listLlmRunArtifacts, removeArtifact} from "./lib/llm-run-store.mjs";

const DAY_MS = 24 * 60 * 60 * 1000;

const parseArgs = (argv) => {
  const options = {
    llmRunRoot: "data/llm-runs",
    rawPayloadRoot: "data/raw-payloads",
    llmDays: 14,
    rawDays: 30,
    rejectedDays: 14,
    database: null,
    now: null,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === "--llm-run-root") {
      options.llmRunRoot = argv[index + 1];
      index += 1;
    } else if (arg === "--raw-payload-root") {
      options.rawPayloadRoot = argv[index + 1];
      index += 1;
    } else if (arg === "--llm-days") {
      options.llmDays = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--raw-days") {
      options.rawDays = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--rejected-days") {
      options.rejectedDays = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--database") {
      options.database = argv[index + 1];
      index += 1;
    } else if (arg === "--now") {
      options.now = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  return options;
};

const pythonExecutable = () => process.env.PYTHON || (process.platform === "win32" ? "venv\\Scripts\\python.exe" : "python");

const listFiles = (root) => {
  const files = [];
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
      } else if (entry.isFile()) {
        files.push(entryPath);
      }
    }
  };
  walk(path.resolve(root));
  return files;
};

const removeEmptyParents = (start, root) => {
  const resolvedRoot = path.resolve(root);
  let current = path.dirname(start);
  while (current.startsWith(resolvedRoot) && current !== resolvedRoot) {
    try {
      rmSync(current, {recursive: false});
    } catch {
      break;
    }
    current = path.dirname(current);
  }
};

const removeOlderThan = ({files, root, cutoffMs, timestampFor}) => {
  let removed = 0;
  for (const filePath of files) {
    const timestampMs = timestampFor(filePath);
    if (timestampMs < cutoffMs) {
      removeArtifact(filePath);
      removeEmptyParents(filePath, root);
      removed += 1;
    }
  }
  return removed;
};

try {
  const options = parseArgs(process.argv.slice(2));
  if (options.database) {
    const args = [
      "scripts/apply_retention_policy_db.py",
      "--database",
      options.database,
      "--llm-days",
      String(options.llmDays),
      "--rejected-days",
      String(options.rejectedDays),
    ];
    if (options.now) {
      args.push("--now", options.now);
    }
    const result = spawnSync(pythonExecutable(), args, {encoding: "utf-8"});
    if (result.stdout) {
      process.stdout.write(result.stdout);
    }
    if (result.stderr) {
      process.stderr.write(result.stderr);
    }
    process.exitCode = result.status ?? 1;
    process.exit();
  }

  const nowMs = options.now ? Date.parse(options.now) : Date.now();
  if (!Number.isFinite(nowMs)) {
    throw new Error("--now must be a valid ISO date when provided");
  }
  const removedLlm = removeOlderThan({
    files: listLlmRunArtifacts(options.llmRunRoot),
    root: options.llmRunRoot,
    cutoffMs: nowMs - options.llmDays * DAY_MS,
    timestampFor: createdAtMsForArtifact,
  });
  const removedRaw = removeOlderThan({
    files: listFiles(options.rawPayloadRoot),
    root: options.rawPayloadRoot,
    cutoffMs: nowMs - options.rawDays * DAY_MS,
    timestampFor: (filePath) => statSync(filePath).mtimeMs,
  });

  console.log(`Removed ${removedLlm} LLM artifact(s) older than ${options.llmDays} day(s).`);
  console.log(`Removed ${removedRaw} raw payload artifact(s) older than ${options.rawDays} day(s).`);
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
