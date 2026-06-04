import {copyFileSync, existsSync, mkdirSync, writeFileSync} from "node:fs";
import path from "node:path";
import {spawnSync} from "node:child_process";

const ENTRYPOINT = "render/remotion/index.ts";
const COMPOSITION_ID = "DailyTechNewsShort";
const FPS = 30;
const WIDTH = 1080;
const HEIGHT = 1920;
const DURATION_IN_FRAMES = 1800;
const DEFAULT_OUT_DIR = "data/renders/daily-tech-news-short";
const DEFAULT_SRT_PATH = "data/voice-renders/demo.srt";
const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";
const DEFAULT_AUDIO_PATH = "data/voice-renders/latest.mp3";
const PUBLIC_AUDIO_PATH = "public/mvp/latest.mp3";
const DEFAULT_THUMBNAIL_FRAME = 90;
const REMOTION_CLI_PATH = path.resolve("node_modules/@remotion/cli/remotion-cli.js");

const parseArgs = (argv) => {
  const options = {
    dryRun: false,
    outDir: DEFAULT_OUT_DIR,
    audioPath: DEFAULT_AUDIO_PATH,
    scenePlanPath: DEFAULT_SCENE_PLAN_PATH,
    srtPath: DEFAULT_SRT_PATH,
    thumbnailFrame: DEFAULT_THUMBNAIL_FRAME,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--dry-run") {
      options.dryRun = true;
    } else if (arg === "--audio") {
      options.audioPath = argv[index + 1];
      index += 1;
    } else if (arg === "--out-dir") {
      options.outDir = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-plan") {
      options.scenePlanPath = argv[index + 1];
      index += 1;
    } else if (arg === "--srt") {
      options.srtPath = argv[index + 1];
      index += 1;
    } else if (arg === "--thumbnail-frame") {
      options.thumbnailFrame = Number(argv[index + 1]);
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (
    !options.outDir ||
    !options.audioPath ||
    !options.scenePlanPath ||
    !options.srtPath ||
    !Number.isFinite(options.thumbnailFrame)
  ) {
    throw new Error("Invalid export options");
  }

  return options;
};

const runCommand = (remotionArgs, dryRun) => {
  const command = process.execPath;
  const commandArgs = [REMOTION_CLI_PATH, ...remotionArgs];
  const printable = [command, ...commandArgs].join(" ");

  if (dryRun) {
    console.log(`[dry-run] ${printable}`);
    return;
  }

  const result = spawnSync(command, commandArgs, {
    shell: false,
    stdio: "inherit",
  });

  if (result.status !== 0) {
    throw new Error(`Command failed: ${printable}`);
  }
};

const toRelativePath = (filePath) => path.relative(process.cwd(), filePath).replaceAll("\\", "/");

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const outDir = path.resolve(options.outDir);
  const mp4Path = path.join(outDir, "daily-tech-news-short.mp4");
  const subtitlesPath = path.join(outDir, "subtitles.srt");
  const thumbnailPath = path.join(outDir, "thumbnail.png");
  const metadataPath = path.join(outDir, "metadata.json");
  const audioPath = path.resolve(options.audioPath);
  const publicAudioPath = path.resolve(PUBLIC_AUDIO_PATH);
  const scenePlanPath = path.resolve(options.scenePlanPath);

  if (!existsSync(audioPath)) {
    throw new Error(`MVP voice audio not found: ${options.audioPath}`);
  }

  if (!existsSync(scenePlanPath)) {
    throw new Error(`ScenePlan file not found: ${options.scenePlanPath}`);
  }

  mkdirSync(outDir, {recursive: true});
  mkdirSync(path.dirname(publicAudioPath), {recursive: true});

  if (!options.dryRun) {
    copyFileSync(audioPath, publicAudioPath);
  }

  runCommand(
    [
      "render",
      ENTRYPOINT,
      COMPOSITION_ID,
      mp4Path,
      "--codec=h264",
      "--props",
      scenePlanPath,
    ],
    options.dryRun,
  );
  runCommand(
    [
      "still",
      ENTRYPOINT,
      COMPOSITION_ID,
      thumbnailPath,
      `--frame=${options.thumbnailFrame}`,
      "--props",
      scenePlanPath,
    ],
    options.dryRun,
  );

  if (!options.dryRun) {
    copyFileSync(options.srtPath, subtitlesPath);
  }

  const durationSeconds = DURATION_IN_FRAMES / FPS;
  const metadata = {
    exportedAt: new Date().toISOString(),
    compositionId: COMPOSITION_ID,
    fps: FPS,
    width: WIDTH,
    height: HEIGHT,
    durationInFrames: DURATION_IN_FRAMES,
    durationSeconds,
    thumbnailFrame: options.thumbnailFrame,
    artifacts: {
      mp4: toRelativePath(mp4Path),
      srt: toRelativePath(subtitlesPath),
      thumbnail: toRelativePath(thumbnailPath),
      metadata: toRelativePath(metadataPath),
    },
    sourceAudio: options.audioPath.replaceAll("\\", "/"),
    sourceScenePlan: options.scenePlanPath.replaceAll("\\", "/"),
    sourceSrt: options.srtPath.replaceAll("\\", "/"),
  };

  writeFileSync(metadataPath, `${JSON.stringify(metadata, null, 2)}\n`, "utf-8");
  console.log(`Exported MVP render artifacts to ${toRelativePath(outDir)}`);
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
