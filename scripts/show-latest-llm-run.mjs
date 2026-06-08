import {spawnSync} from "node:child_process";
import {latestLlmRunArtifact, readLlmArtifact} from "./lib/llm-run-store.mjs";

const parseArgs = (argv) => {
  const options = {root: "data/llm-runs", database: null};
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === "--root") {
      options.root = argv[index + 1];
      index += 1;
    } else if (arg === "--database") {
      options.database = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return options;
};

const pythonExecutable = () => process.env.PYTHON || (process.platform === "win32" ? "venv\\Scripts\\python.exe" : "python");

try {
  const options = parseArgs(process.argv.slice(2));
  if (options.database) {
    const result = spawnSync(pythonExecutable(), ["scripts/show_latest_llm_run_db.py", "--database", options.database], {
      encoding: "utf-8",
    });
    if (result.stdout) {
      process.stdout.write(result.stdout);
    }
    if (result.stderr) {
      process.stderr.write(result.stderr);
    }
    process.exitCode = result.status ?? 1;
    process.exit();
  }

  const latestPath = latestLlmRunArtifact(options.root);
  if (!latestPath) {
    console.log(`No LLM run artifacts found under ${options.root}`);
    process.exit(0);
  }

  const artifact = readLlmArtifact(latestPath);
  console.log(`path: ${latestPath}`);
  console.log(`run_id: ${artifact.run_id}`);
  console.log(`agent: ${artifact.agent}`);
  console.log(`item_id: ${artifact.item_id}`);
  console.log(`model: ${artifact.model}`);
  console.log(`created_at: ${artifact.created_at}`);
  console.log(`latency_ms: ${artifact.latency_ms ?? "unknown"}`);
  console.log(`validation_ok: ${artifact.validation?.ok === true}`);
  const errors = Array.isArray(artifact.validation?.errors) ? artifact.validation.errors : [];
  if (errors.length > 0) {
    console.log(`validation_errors: ${errors.join("; ")}`);
  }
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
