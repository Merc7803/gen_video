import {readFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_SCRIPT_DRAFT_PATH = "data/script-drafts/latest.json";
const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";

const parseArgs = (argv) => {
  const options = {
    scriptDraftPath: DEFAULT_SCRIPT_DRAFT_PATH,
    scenePlanPath: DEFAULT_SCENE_PLAN_PATH,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--script-draft") {
      options.scriptDraftPath = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-plan") {
      options.scenePlanPath = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.scriptDraftPath || !options.scenePlanPath) {
    throw new Error("Missing ScriptDraft or ScenePlan path");
  }

  return options;
};

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const hasItems = (value) => Array.isArray(value) && value.length > 0;

const hasRequiredFields = (value, fields) =>
  value &&
  typeof value === "object" &&
  fields.every((field) => typeof value[field] === "string" && value[field].trim().length > 0);

const validateScriptDraft = (scriptDraft) => {
  const errors = [];
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];

  for (const section of sections) {
    const sectionId = section.section_id ?? "(missing section_id)";
    const hasClaims = hasItems(section.claims_ref);

    if (!hasClaims) {
      continue;
    }

    if (!hasItems(section.citations)) {
      errors.push(`ScriptDraft section ${sectionId} has claims_ref but no citations`);
      continue;
    }

    section.citations.forEach((citation, index) => {
      if (!hasRequiredFields(citation, ["url", "source_id", "title"])) {
        errors.push(`ScriptDraft section ${sectionId} citation ${index + 1} is incomplete`);
      }
    });
  }

  return {checked: sections.length, errors};
};

const validateScenePlan = (scenePlan) => {
  const errors = [];
  const scenes = Array.isArray(scenePlan.scenes) ? scenePlan.scenes : [];

  for (const scene of scenes) {
    const sceneId = scene.scene_id ?? "(missing scene_id)";
    const hasClaims = hasItems(scene.claims_ref);

    if (!hasClaims) {
      continue;
    }

    if (!hasRequiredFields(scene.source_card, ["label", "url", "source_id", "title"])) {
      errors.push(`ScenePlan scene ${sceneId} has claims_ref but no complete source_card`);
    }
  }

  return {checked: scenes.length, errors};
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const scriptResult = validateScriptDraft(readJson(options.scriptDraftPath));
  const sceneResult = validateScenePlan(readJson(options.scenePlanPath));
  const errors = [...scriptResult.errors, ...sceneResult.errors];

  if (errors.length > 0) {
    throw new Error(`Citation QA failed:\n${errors.map((error) => `- ${error}`).join("\n")}`);
  }

  console.log(
    `Citation QA OK: checked ${scriptResult.checked} script section(s) ` +
      `and ${sceneResult.checked} scene(s)`,
  );
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
