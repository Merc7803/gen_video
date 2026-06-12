import {existsSync, readFileSync} from "node:fs";
import path from "node:path";

const ENV_LINE_PATTERN = /^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)?\s*$/;

const unquoteValue = (value) => {
  const trimmed = String(value ?? "").trim();
  if (
    (trimmed.startsWith('"') && trimmed.endsWith('"')) ||
    (trimmed.startsWith("'") && trimmed.endsWith("'"))
  ) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
};

export const parseDotenv = (content) => {
  const values = {};
  for (const line of String(content || "").split(/\r?\n/u)) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#")) {
      continue;
    }
    const match = ENV_LINE_PATTERN.exec(line);
    if (!match) {
      continue;
    }
    values[match[1]] = unquoteValue(match[2]);
  }
  return values;
};

export const loadDotenv = ({cwd = process.cwd(), env = process.env, fileName = ".env"} = {}) => {
  const dotenvPath = path.resolve(cwd, fileName);
  if (!existsSync(dotenvPath)) {
    return [];
  }

  const parsed = parseDotenv(readFileSync(dotenvPath, "utf-8"));
  const loaded = [];
  for (const [key, value] of Object.entries(parsed)) {
    if (env[key] === undefined) {
      env[key] = value;
      loaded.push(key);
    }
  }
  return loaded;
};

if (process.env.DISABLE_DOTENV !== "1") {
  loadDotenv();
}
