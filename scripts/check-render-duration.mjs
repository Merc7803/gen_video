import path from "node:path";
import {spawnSync} from "node:child_process";
import {existsSync} from "node:fs";

const DEFAULT_VIDEO_PATH = "data/renders/daily-tech-news-short/daily-tech-news-short.mp4";
const MIN_DURATION_SECONDS = 90;
const MAX_DURATION_SECONDS = 120;
const REMOTION_FFPROBE_PATH = path.resolve(
  "node_modules/@remotion/compositor-win32-x64-msvc/ffprobe.exe",
);

const parseArgs = (argv) => {
  const options = {
    videoPath: DEFAULT_VIDEO_PATH,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--video") {
      options.videoPath = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.videoPath) {
    throw new Error("Missing video path");
  }

  return options;
};

const getFfprobeCandidates = () => [
  process.env.FFPROBE_PATH,
  existsSync(REMOTION_FFPROBE_PATH) ? REMOTION_FFPROBE_PATH : undefined,
  "ffprobe",
];

const readVideoDurationSeconds = (videoPath) => {
  const ffprobeArgs = [
    "-v",
    "error",
    "-show_entries",
    "format=duration",
    "-of",
    "default=noprint_wrappers=1:nokey=1",
    videoPath,
  ];

  for (const candidate of getFfprobeCandidates()) {
    if (!candidate) {
      continue;
    }

    const result = spawnSync(candidate, ffprobeArgs, {
      encoding: "utf-8",
      shell: false,
    });

    if (result.error) {
      if (result.error.code === "ENOENT") {
        continue;
      }

      throw new Error(`Could not start ffprobe: ${result.error.message}`);
    }

    if (result.status !== 0) {
      const stderr = result.stderr?.trim() ?? "";
      const stdout = result.stdout?.trim() ?? "";
      const detail = stderr || stdout || "ffprobe failed";
      throw new Error(`Could not read video duration with ffprobe: ${detail}`);
    }

    const output = result.stdout?.trim() ?? "";
    const duration = Number(output);
    if (!Number.isFinite(duration)) {
      throw new Error(`Invalid ffprobe duration output: ${output}`);
    }

    return duration;
  }

  throw new Error("Could not start ffprobe: no ffprobe binary found");
};

const assertDurationInTargetRange = (durationSeconds, videoPath) => {
  if (durationSeconds < MIN_DURATION_SECONDS || durationSeconds > MAX_DURATION_SECONDS) {
    throw new Error(
      `Video duration ${durationSeconds.toFixed(2)}s is outside target range ` +
        `${MIN_DURATION_SECONDS}-${MAX_DURATION_SECONDS}s: ${videoPath}`,
    );
  }
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const videoPath = path.resolve(options.videoPath);
  const durationSeconds = readVideoDurationSeconds(videoPath);

  assertDurationInTargetRange(durationSeconds, videoPath);
  console.log(
    `Video duration OK: ${durationSeconds.toFixed(2)}s ` +
      `within ${MIN_DURATION_SECONDS}-${MAX_DURATION_SECONDS}s`,
  );
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
