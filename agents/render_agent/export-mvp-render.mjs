import {copyFileSync, existsSync, mkdirSync, readFileSync, writeFileSync} from "node:fs";
import path from "node:path";
import {spawnSync} from "node:child_process";
import {fileURLToPath} from "node:url";

import {DEFAULT_RENDER_PRESET, resolveRenderPreset} from "./render-presets.mjs";
import {buildRenderMetadata, renderPathForMetadata} from "./render-metadata.mjs";
import {checksumFile} from "./render-bundle.mjs";

const ENTRYPOINT = "render/remotion/index.ts";
const COMPOSITION_ID = "DailyTechNewsShort";
const DURATION_IN_FRAMES = 1800;
const DEFAULT_OUT_DIR = "data/renders/daily-tech-news-short";
const DEFAULT_SRT_PATH = "data/voice-renders/demo.srt";
const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";
const DEFAULT_SCRIPT_DRAFT_PATH = "data/script-drafts/latest.json";
const DEFAULT_RANKED_STORIES_PATH = "data/ranked-stories/latest.json";
const DEFAULT_AUDIO_PATH = "data/voice-renders/latest.mp3";
const PUBLIC_AUDIO_PATH = "public/mvp/latest.mp3";
const REMOTION_CLI_PATH = path.resolve("node_modules/@remotion/cli/remotion-cli.js");

const parseArgs = (argv) => {
  const options = {
    dryRun: false,
    outDir: DEFAULT_OUT_DIR,
    audioPath: DEFAULT_AUDIO_PATH,
    assetManifestPath: null,
    renderBundlePath: null,
    scenePlanPath: DEFAULT_SCENE_PLAN_PATH,
    scriptDraftPath: DEFAULT_SCRIPT_DRAFT_PATH,
    rankedStoriesPath: DEFAULT_RANKED_STORIES_PATH,
    srtPath: DEFAULT_SRT_PATH,
    presetName: DEFAULT_RENDER_PRESET,
    thumbnailFrame: null,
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
    } else if (arg === "--render-bundle") {
      options.renderBundlePath = argv[index + 1];
      index += 1;
    } else if (arg === "--asset-manifest") {
      options.assetManifestPath = argv[index + 1];
      index += 1;
    } else if (arg === "--preset") {
      options.presetName = argv[index + 1];
      index += 1;
    } else if (arg === "--scene-plan") {
      options.scenePlanPath = argv[index + 1];
      index += 1;
    } else if (arg === "--script-draft") {
      options.scriptDraftPath = argv[index + 1];
      index += 1;
    } else if (arg === "--ranked-stories") {
      options.rankedStoriesPath = argv[index + 1];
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
    !options.scriptDraftPath ||
    !options.rankedStoriesPath ||
    !options.srtPath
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

const renderArgsForPreset = (preset, mp4Path, scenePlanPath) => [
  "render",
  ENTRYPOINT,
  COMPOSITION_ID,
  mp4Path,
  `--codec=${preset.codec}`,
  `--crf=${preset.crf}`,
  `--scale=${preset.scale}`,
  "--props",
  scenePlanPath,
];

const stillArgsForPreset = (preset, thumbnailPath, scenePlanPath) => [
  "still",
  ENTRYPOINT,
  COMPOSITION_ID,
  thumbnailPath,
  `--frame=${preset.thumbnailFrame}`,
  `--scale=${preset.scale}`,
  "--props",
  scenePlanPath,
];

export const exportMvpRender = (argv = process.argv.slice(2)) => {
  const options = parseArgs(argv);
  const preset = resolveRenderPreset(options.presetName);
  const renderSettings = {
    ...preset,
    preset: preset.name,
    thumbnailFrame: options.thumbnailFrame ?? preset.thumbnailFrame,
  };
  const outDir = path.resolve(options.outDir);
  const mp4Path = path.join(outDir, "daily-tech-news-short.mp4");
  const subtitlesPath = path.join(outDir, "subtitles.srt");
  const thumbnailPath = path.join(outDir, "thumbnail.png");
  const metadataPath = path.join(outDir, "metadata.json");
  const exportedManifestPath = path.join(outDir, "asset-manifest.json");
  const audioPath = path.resolve(options.audioPath);
  const publicAudioPath = path.resolve(PUBLIC_AUDIO_PATH);
  const scenePlanPath = path.resolve(options.scenePlanPath);
  const renderBundlePath = options.renderBundlePath ? path.resolve(options.renderBundlePath) : null;
  const assetManifestPath = options.assetManifestPath ? path.resolve(options.assetManifestPath) : null;
  const scriptDraftPath = path.resolve(options.scriptDraftPath);
  const rankedStoriesPath = path.resolve(options.rankedStoriesPath);

  if (!existsSync(audioPath)) {
    throw new Error(`MVP voice audio not found: ${options.audioPath}`);
  }

  if (renderBundlePath && !existsSync(renderBundlePath)) {
    throw new Error(`RenderBundle file not found: ${options.renderBundlePath}`);
  }

  if (!renderBundlePath && !existsSync(scenePlanPath)) {
    throw new Error(`ScenePlan file not found: ${options.scenePlanPath}`);
  }
  if (assetManifestPath && !existsSync(assetManifestPath)) {
    throw new Error(`Asset manifest file not found: ${options.assetManifestPath}`);
  }

  if (!existsSync(scriptDraftPath)) {
    throw new Error(`ScriptDraft file not found: ${options.scriptDraftPath}`);
  }

  if (!existsSync(rankedStoriesPath)) {
    throw new Error(`Ranked stories file not found: ${options.rankedStoriesPath}`);
  }

  mkdirSync(outDir, {recursive: true});
  mkdirSync(path.dirname(publicAudioPath), {recursive: true});

  if (!options.dryRun) {
    copyFileSync(audioPath, publicAudioPath);
  }

  const propsPath = renderBundlePath ?? scenePlanPath;
  runCommand(renderArgsForPreset(renderSettings, mp4Path, propsPath), options.dryRun);
  runCommand(stillArgsForPreset(renderSettings, thumbnailPath, propsPath), options.dryRun);

  if (!options.dryRun) {
    copyFileSync(options.srtPath, subtitlesPath);
  }
  if (assetManifestPath) {
    copyFileSync(assetManifestPath, exportedManifestPath);
  }

  const renderBundle = renderBundlePath
    ? JSON.parse(readFileSync(renderBundlePath, "utf-8"))
    : null;
  const durationInFrames = renderBundle?.duration_sec
    ? Math.round(renderBundle.duration_sec * renderSettings.fps)
    : DURATION_IN_FRAMES;

  const metadata = buildRenderMetadata({
    artifacts: {
      mp4: renderPathForMetadata(mp4Path),
      srt: renderPathForMetadata(subtitlesPath),
      thumbnail: renderPathForMetadata(thumbnailPath),
      metadata: renderPathForMetadata(metadataPath),
      asset_manifest: assetManifestPath ? renderPathForMetadata(exportedManifestPath) : null,
    },
    audioPath: options.audioPath,
    compositionId: COMPOSITION_ID,
    durationInFrames,
    assetManifestPath: assetManifestPath ? exportedManifestPath : null,
    assetManifestChecksum: assetManifestPath ? checksumFile(exportedManifestPath) : null,
    rankedStoriesPath,
    renderSettings,
    renderBundlePath,
    scenePlanPath,
    scriptDraftPath,
    srtPath: options.srtPath,
  });

  writeFileSync(metadataPath, `${JSON.stringify(metadata, null, 2)}\n`, "utf-8");
  console.log(`Exported MVP render artifacts to ${renderPathForMetadata(outDir)}`);
};

const isMain = process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);

if (isMain) {
  try {
    exportMvpRender();
  } catch (error) {
    console.error(error instanceof Error ? error.message : error);
    process.exit(1);
  }
}
