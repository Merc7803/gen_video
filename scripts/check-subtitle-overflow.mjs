import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";

const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";
const DEFAULT_SRT_PATH = "data/voice-renders/latest.srt";
const DEFAULT_REPORT_OUTPUT_PATH = "data/voice-renders/subtitle-overflow-report.md";
const DEFAULT_MAX_CUE_CHARS = 90;
const DEFAULT_MAX_SCENE_CHARS = 180;
const DEFAULT_MAX_ESTIMATED_LINES = 3;
const DEFAULT_CHARS_PER_LINE = 32;

const parseArgs = (argv) => {
  const options = {
    scenePlanPath: DEFAULT_SCENE_PLAN_PATH,
    srtPath: DEFAULT_SRT_PATH,
    reportOutputPath: DEFAULT_REPORT_OUTPUT_PATH,
    maxCueChars: DEFAULT_MAX_CUE_CHARS,
    maxSceneChars: DEFAULT_MAX_SCENE_CHARS,
    maxEstimatedLines: DEFAULT_MAX_ESTIMATED_LINES,
    charsPerLine: DEFAULT_CHARS_PER_LINE,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === "--scene-plan") {
      options.scenePlanPath = argv[index + 1];
      index += 1;
    } else if (arg === "--srt") {
      options.srtPath = argv[index + 1];
      index += 1;
    } else if (arg === "--report-output") {
      options.reportOutputPath = argv[index + 1];
      index += 1;
    } else if (arg === "--max-cue-chars") {
      options.maxCueChars = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--max-scene-chars") {
      options.maxSceneChars = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--max-lines") {
      options.maxEstimatedLines = Number(argv[index + 1]);
      index += 1;
    } else if (arg === "--chars-per-line") {
      options.charsPerLine = Number(argv[index + 1]);
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  return options;
};

const cleanText = (value) => (typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "");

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
        text: cleanText(lines.slice(timingLineIndex + 1).join(" ")),
      };
    });

const overlaps = (cue, scene) => cue.startSec < scene.end_sec && cue.endSec > scene.start_sec;

const analyzeScene = (scene, cues, options) => {
  const sceneCues = cues.filter((cue) => overlaps(cue, scene));
  const maxCueLength = Math.max(0, ...sceneCues.map((cue) => cue.text.length));
  const totalChars = sceneCues.reduce((total, cue) => total + cue.text.length, 0);
  const estimatedLines = Math.max(0, ...sceneCues.map((cue) => Math.ceil(cue.text.length / options.charsPerLine)));
  const warnings = [];

  if (maxCueLength > options.maxCueChars) {
    warnings.push(`cue too long (${maxCueLength}/${options.maxCueChars})`);
  }
  if (totalChars > options.maxSceneChars) {
    warnings.push(`scene text too dense (${totalChars}/${options.maxSceneChars})`);
  }
  if (estimatedLines > options.maxEstimatedLines) {
    warnings.push(`estimated lines too high (${estimatedLines}/${options.maxEstimatedLines})`);
  }

  return {
    sceneId: scene.scene_id,
    cueCount: sceneCues.length,
    maxCueLength,
    totalChars,
    estimatedLines,
    status: warnings.length > 0 ? "warning" : "ok",
    warnings,
  };
};

const writeReport = (scenePlan, cues, options) => {
  const scenes = Array.isArray(scenePlan.scenes) ? scenePlan.scenes : [];
  const rows = scenes.map((scene) => analyzeScene(scene, cues, options));
  const warningCount = rows.filter((row) => row.status === "warning").length;
  const lines = [
    "# Subtitle Overflow Report",
    "",
    `scene_plan_id: ${scenePlan.scene_plan_id ?? "(unknown)"}`,
    `status: ${warningCount > 0 ? "warning" : "ok"}`,
    `warning scenes: ${warningCount}`,
    "",
    "| scene | status | cues | max cue chars | total chars | estimated lines | warnings |",
    "| --- | --- | ---: | ---: | ---: | ---: | --- |",
  ];

  for (const row of rows) {
    lines.push(
      `| ${row.sceneId} | ${row.status} | ${row.cueCount} | ${row.maxCueLength} | ${row.totalChars} | ${row.estimatedLines} | ${row.warnings.join("; ") || "-"} |`,
    );
  }

  const reportPath = path.resolve(options.reportOutputPath);
  mkdirSync(path.dirname(reportPath), {recursive: true});
  writeFileSync(reportPath, `${lines.join("\n")}\n`, "utf-8");
  console.log(`Subtitle overflow report written: ${options.reportOutputPath}`);
};

try {
  const options = parseArgs(process.argv.slice(2));
  const scenePlan = readJson(options.scenePlanPath);
  const cues = parseSrtCues(readFileSync(path.resolve(options.srtPath), "utf-8"));
  writeReport(scenePlan, cues, options);
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
}
