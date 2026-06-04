import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_INPUT_PATH = "data/script-drafts/latest.json";
const DEFAULT_OUTPUT_PATH = "data/scene-plans/latest.json";
const HOOK_DURATION_SEC = 5;
const OUTRO_DURATION_SEC = 5;
const VIDEO_FORMAT = {
  aspect_ratio: "9:16",
  width: 1080,
  height: 1920,
  fps: 30,
};

const parseArgs = (argv) => {
  const options = {
    inputPath: DEFAULT_INPUT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--input") {
      options.inputPath = argv[index + 1];
      index += 1;
    } else if (arg === "--output") {
      options.outputPath = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.inputPath || !options.outputPath) {
    throw new Error("Missing input or output path");
  }

  return options;
};

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const trimText = (value, fallback, maxLength) => {
  const text = typeof value === "string" && value.trim() ? value.trim() : fallback;
  return text.slice(0, maxLength);
};

const firstCitationFor = (section) => {
  const citation = Array.isArray(section.citations) ? section.citations[0] : null;

  if (
    !citation ||
    typeof citation.url !== "string" ||
    typeof citation.source_id !== "string" ||
    typeof citation.title !== "string"
  ) {
    throw new Error(`Section ${section.section_id ?? "(missing section_id)"} has no complete citation`);
  }

  return citation;
};

const toSourceCard = (citation) => ({
  label: `Nguồn: ${trimText(citation.source_id, "source", 120)}`,
  url: trimText(citation.url, "", 300),
  source_id: trimText(citation.source_id, "", 120),
  title: trimText(citation.title, "", 300),
});

const toHookScene = (scriptDraft) => ({
  scene_id: "scene_1",
  section_id: "hook",
  start_sec: 0,
  end_sec: HOOK_DURATION_SEC,
  visual_type: "hook_card",
  on_screen_text: ["Bản tin AI hôm nay"],
  subtitle_text: trimText(scriptDraft.hook, "Ba tin AI đáng chú ý hôm nay.", 500),
  subtitle_mode: "burned_in",
  asset_refs: [],
  claims_ref: [],
  source_card: null,
});

const toFactualScene = (section, index, startSec, endSec) => {
  const citation = firstCitationFor(section);

  return {
    scene_id: `scene_${index + 2}`,
    section_id: trimText(section.section_id, `section_${index + 1}`, 120),
    start_sec: startSec,
    end_sec: endSec,
    visual_type: "article_source_card",
    on_screen_text: [trimText(section.headline, `Tin AI ${index + 1}`, 120)],
    subtitle_text: trimText(section.narration, `Tin AI ${index + 1}.`, 500),
    subtitle_mode: "burned_in",
    asset_refs: [],
    claims_ref: Array.isArray(section.claims_ref) ? section.claims_ref : [],
    source_card: toSourceCard(citation),
  };
};

const toOutroScene = (scriptDraft, sceneNumber, startSec, endSec) => ({
  scene_id: `scene_${sceneNumber}`,
  section_id: "outro",
  start_sec: startSec,
  end_sec: endSec,
  visual_type: "outro_card",
  on_screen_text: ["Tóm tắt nhanh"],
  subtitle_text: trimText(scriptDraft.closing, "Theo dõi để cập nhật tin AI mới mỗi ngày.", 500),
  subtitle_mode: "burned_in",
  asset_refs: [],
  claims_ref: [],
  source_card: null,
});

const buildScenePlan = (scriptDraft) => {
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];
  if (sections.length === 0) {
    throw new Error("ScriptDraft has no sections");
  }

  if (sections.length + 2 > 12) {
    throw new Error("ScenePlan would exceed the 12 scene MVP limit");
  }

  const targetDurationSec = Number.isFinite(scriptDraft.target_duration_sec)
    ? scriptDraft.target_duration_sec
    : 60;
  const factualDurationSec = (targetDurationSec - HOOK_DURATION_SEC - OUTRO_DURATION_SEC) / sections.length;
  const scenes = [toHookScene(scriptDraft)];

  sections.forEach((section, index) => {
    const startSec = HOOK_DURATION_SEC + factualDurationSec * index;
    const endSec = startSec + factualDurationSec;
    scenes.push(toFactualScene(section, index, startSec, endSec));
  });

  scenes.push(toOutroScene(scriptDraft, scenes.length + 1, targetDurationSec - OUTRO_DURATION_SEC, targetDurationSec));

  return {
    schema_version: "1",
    scene_plan_id: "scene_plan_mvp_latest",
    script_id: trimText(scriptDraft.script_id, "script_mvp_latest", 120),
    video_format: VIDEO_FORMAT,
    scenes,
  };
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const outputPath = path.resolve(options.outputPath);
  const scenePlan = buildScenePlan(readJson(options.inputPath));

  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(scenePlan, null, 2)}\n`, "utf-8");
  console.log(`Generated ScenePlan with ${scenePlan.scenes.length} scene(s): ${options.outputPath}`);
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
