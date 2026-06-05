import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_SCRIPT_DRAFT_PATH = "data/script-drafts/latest.json";
const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";
const DEFAULT_SRT_PATH = "data/voice-renders/latest.srt";
const DEFAULT_OUTPUT_PATH = "data/scene-plans/latest.json";

const parseArgs = (argv) => {
  const options = {
    scriptDraftPath: DEFAULT_SCRIPT_DRAFT_PATH,
    scenePlanPath: DEFAULT_SCENE_PLAN_PATH,
    srtPath: DEFAULT_SRT_PATH,
    outputPath: DEFAULT_OUTPUT_PATH,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--script-draft") {
      options.scriptDraftPath = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-plan") {
      options.scenePlanPath = argv[index + 1];
      index += 1;
    } else if (arg === "--srt") {
      options.srtPath = argv[index + 1];
      index += 1;
    } else if (arg === "--output") {
      options.outputPath = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.scriptDraftPath || !options.scenePlanPath || !options.srtPath || !options.outputPath) {
    throw new Error("Missing script draft, scene plan, SRT, or output path");
  }

  return options;
};

const readJson = (filePath) => JSON.parse(readFileSync(path.resolve(filePath), "utf-8"));

const toSeconds = (timestamp) => {
  const match = timestamp.match(/^(\d{2}):(\d{2}):(\d{2}),(\d{3})$/);
  if (!match) {
    throw new Error(`Invalid SRT timestamp: ${timestamp}`);
  }

  const [, hours, minutes, seconds, millis] = match;
  return Number(hours) * 3600 + Number(minutes) * 60 + Number(seconds) + Number(millis) / 1000;
};

const parseSrtCues = (srtText) =>
  srtText
    .trim()
    .split(/\r?\n\r?\n/)
    .filter(Boolean)
    .map((block) => {
      const lines = block.split(/\r?\n/);
      const timingLineIndex = lines.findIndex((line) => line.includes("-->"));
      const timingLine = lines[timingLineIndex];
      if (!timingLine) {
        throw new Error("Invalid SRT cue without timing line");
      }

      const [start, end] = timingLine.split("-->").map((value) => value.trim());
      return {
        startSec: toSeconds(start),
        endSec: toSeconds(end),
        text: lines
          .slice(timingLineIndex + 1)
          .join(" ")
          .trim(),
      };
    });

const countNarrationSegments = (value) => {
  if (typeof value !== "string" || !value.trim()) {
    return 1;
  }

  const segments = value
    .trim()
    .split(/(?<=[.!?。！？])\s+/u)
    .map((segment) => segment.trim())
    .filter(Boolean);

  return Math.max(segments.length, 1);
};

const buildCueGroups = (scriptDraft, cues) => {
  const sections = Array.isArray(scriptDraft.sections) ? scriptDraft.sections : [];
  const expectedGroups = [
    {sectionId: "hook", cueCount: countNarrationSegments(scriptDraft.hook)},
    ...sections.map((section, index) => ({
      sectionId: typeof section.section_id === "string" ? section.section_id : `section_${index + 1}`,
      cueCount: countNarrationSegments(section.narration),
    })),
    {sectionId: "outro", cueCount: countNarrationSegments(scriptDraft.closing)},
  ];

  const expectedCueCount = expectedGroups.reduce((total, group) => total + group.cueCount, 0);
  if (expectedCueCount !== cues.length) {
    throw new Error(`SRT cue count ${cues.length} does not match ScriptDraft segment count ${expectedCueCount}`);
  }

  let cueIndex = 0;
  return expectedGroups.map((group) => {
    const groupCues = cues.slice(cueIndex, cueIndex + group.cueCount);
    cueIndex += group.cueCount;

    return {
      sectionId: group.sectionId,
      startSec: groupCues[0].startSec,
      endSec: groupCues.at(-1).endSec,
      cues: groupCues,
    };
  });
};

const alignScenePlan = (scriptDraft, scenePlan, cues) => {
  const cueGroupsBySection = new Map(
    buildCueGroups(scriptDraft, cues).map((group) => [group.sectionId, group]),
  );
  const sceneCountBySection = scenePlan.scenes.reduce((counts, scene) => {
    counts.set(scene.section_id, (counts.get(scene.section_id) ?? 0) + 1);
    return counts;
  }, new Map());
  const cueIndexBySection = new Map();

  let previousEndSec = 0;
  const scenes = scenePlan.scenes.map((scene, index) => {
    const group = cueGroupsBySection.get(scene.section_id);
    if (!group) {
      return scene;
    }

    const sceneCount = sceneCountBySection.get(scene.section_id) ?? 1;
    const currentCueIndex = cueIndexBySection.get(scene.section_id) ?? 0;
    const sceneCues =
      sceneCount > 1
        ? [group.cues[Math.min(currentCueIndex, group.cues.length - 1)]]
        : group.cues.slice(currentCueIndex);

    cueIndexBySection.set(scene.section_id, currentCueIndex + sceneCues.length);

    const firstCue = sceneCues[0] ?? group.cues[0];
    const lastCue = sceneCues.at(-1) ?? group.cues.at(-1);
    const startSec = index === 0 ? 0 : Math.max(firstCue.startSec, previousEndSec);
    const endSec = Math.max(lastCue.endSec, startSec + 0.1);
    previousEndSec = endSec;

    return {
      ...scene,
      start_sec: Number(startSec.toFixed(3)),
      end_sec: Number(endSec.toFixed(3)),
    };
  });

  return {
    ...scenePlan,
    scenes,
  };
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const outputPath = path.resolve(options.outputPath);
  const scriptDraft = readJson(options.scriptDraftPath);
  const scenePlan = readJson(options.scenePlanPath);
  const cues = parseSrtCues(readFileSync(path.resolve(options.srtPath), "utf-8"));
  const alignedScenePlan = alignScenePlan(scriptDraft, scenePlan, cues);
  const finalScene = alignedScenePlan.scenes.at(-1);

  mkdirSync(path.dirname(outputPath), {recursive: true});
  writeFileSync(outputPath, `${JSON.stringify(alignedScenePlan, null, 2)}\n`, "utf-8");
  console.log(`Aligned ScenePlan to SRT duration: ${finalScene?.end_sec ?? 0}s`);
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
