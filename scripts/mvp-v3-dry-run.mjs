import {copyFileSync, existsSync, mkdirSync, readFileSync} from "node:fs";
import path from "node:path";
import {spawnSync} from "node:child_process";

const DEFAULT_WORKSPACE = "data";
const FIXTURE_RANKED_STORIES_PATH = "fixtures/mvp-v3/ranked-stories.json";
const DEFAULT_RENDER_PRESET = "demo";

const parseArgs = (argv) => {
  const options = {
    fixture: false,
    renderPreset: DEFAULT_RENDER_PRESET,
    skipRender: false,
    skipVoice: false,
    validateOnly: false,
    workspace: DEFAULT_WORKSPACE,
  };

  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];

    if (arg === "--fixture") {
      options.fixture = true;
    } else if (arg === "--render-preset") {
      options.renderPreset = argv[index + 1];
      index += 1;
    } else if (arg === "--skip-render") {
      options.skipRender = true;
    } else if (arg === "--skip-voice") {
      options.skipVoice = true;
    } else if (arg === "--validate-only") {
      options.validateOnly = true;
    } else if (arg === "--workspace") {
      options.workspace = argv[index + 1];
      index += 1;
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }

  if (!options.workspace) {
    throw new Error("Missing workspace");
  }

  return options;
};

const pathsForWorkspace = (workspace) => {
  const root = path.resolve(workspace);
  return {
    renderDir: path.join(root, "renders", "daily-tech-news-short"),
    scenePlan: path.join(root, "scene-plans", "latest.json"),
    scenePreview: path.join(root, "scene-plans", "preview.md"),
    rankedStories: path.join(root, "ranked-stories", "latest.json"),
    scriptDraft: path.join(root, "script-drafts", "latest.json"),
    subtitleOverflowReport: path.join(root, "voice-renders", "subtitle-overflow-report.md"),
    voiceAudio: path.join(root, "voice-renders", "latest.mp3"),
    voiceSrt: path.join(root, "voice-renders", "latest.srt"),
    voiceText: path.join(root, "voice-renders", "latest.txt"),
  };
};

const readJson = (filePath) => JSON.parse(readFileSync(filePath, "utf-8"));

const ensureParentDir = (filePath) => {
  mkdirSync(path.dirname(filePath), {recursive: true});
};

const runCommand = (command, args, label) => {
  console.log(`[dry-run] ${label}`);
  const result = spawnSync(command, args, {
    cwd: process.cwd(),
    encoding: "utf-8",
    shell: false,
    stdio: "inherit",
  });

  if (result.error) {
    throw new Error(`${label} failed: ${result.error.message}`);
  }

  if (result.status !== 0) {
    throw new Error(`${label} failed with exit code ${result.status}`);
  }
};

const runNodeScript = (scriptPath, args, label) => {
  runCommand(process.execPath, [scriptPath, ...args], label);
};

const collectCitationUrlsFromStory = (story) => {
  const urls = new Set();

  if (typeof story?.url === "string" && story.url.trim()) {
    urls.add(story.url.trim());
  }

  for (const citation of story?.citations ?? []) {
    if (typeof citation?.url === "string" && citation.url.trim()) {
      urls.add(citation.url.trim());
    }
  }

  for (const claim of story?.claims ?? []) {
    for (const citation of claim?.citations ?? []) {
      if (typeof citation?.url === "string" && citation.url.trim()) {
        urls.add(citation.url.trim());
      }
    }
  }

  return urls;
};

const allowedCitationUrls = (rankedStories) => {
  const stories = Array.isArray(rankedStories?.stories) ? rankedStories.stories : [];
  const urls = new Set();

  for (const story of stories) {
    for (const url of collectCitationUrlsFromStory(story)) {
      urls.add(url);
    }
  }

  return urls;
};

const hasClaims = (item) => Array.isArray(item?.claims_ref) && item.claims_ref.length > 0;

const validateScriptCitations = (scriptDraft, allowedUrls) => {
  const errors = [];

  for (const section of scriptDraft?.sections ?? []) {
    if (!hasClaims(section)) {
      continue;
    }

    const sectionId = section.section_id ?? "(missing section_id)";
    const citations = Array.isArray(section.citations) ? section.citations : [];
    if (citations.length === 0) {
      errors.push(`ScriptDraft section ${sectionId} has claim(s) but no citations`);
      continue;
    }

    for (const citation of citations) {
      if (typeof citation?.url !== "string" || !citation.url.trim()) {
        errors.push(`ScriptDraft section ${sectionId} has an incomplete citation`);
      } else if (!allowedUrls.has(citation.url.trim())) {
        errors.push(`ScriptDraft section ${sectionId} citation is not present in ranked stories: ${citation.url}`);
      }
    }
  }

  return errors;
};

const validateSceneCitations = (scenePlan, allowedUrls) => {
  const errors = [];

  for (const scene of scenePlan?.scenes ?? []) {
    if (!hasClaims(scene)) {
      continue;
    }

    const sceneId = scene.scene_id ?? "(missing scene_id)";
    const sourceCard = scene.source_card;
    if (!sourceCard || typeof sourceCard !== "object") {
      errors.push(`ScenePlan scene ${sceneId} has claim(s) but no source_card`);
      continue;
    }

    if (
      typeof sourceCard.url !== "string" ||
      !sourceCard.url.trim() ||
      typeof sourceCard.source_id !== "string" ||
      !sourceCard.source_id.trim() ||
      typeof sourceCard.title !== "string" ||
      !sourceCard.title.trim()
    ) {
      errors.push(`ScenePlan scene ${sceneId} has an incomplete source_card`);
    } else if (!allowedUrls.has(sourceCard.url.trim())) {
      errors.push(`ScenePlan scene ${sceneId} source_card citation is not present in ranked stories: ${sourceCard.url}`);
    }
  }

  return errors;
};

const validateCitations = ({rankedStoriesPath, scenePlanPath, scriptDraftPath}) => {
  const rankedStories = readJson(rankedStoriesPath);
  const scriptDraft = readJson(scriptDraftPath);
  const scenePlan = readJson(scenePlanPath);
  const allowedUrls = allowedCitationUrls(rankedStories);
  const errors = [
    ...validateScriptCitations(scriptDraft, allowedUrls),
    ...validateSceneCitations(scenePlan, allowedUrls),
  ];

  if (errors.length > 0) {
    throw new Error(`Citation QA failed:\n- ${errors.join("\n- ")}`);
  }

  return {rankedStories, scenePlan, scriptDraft};
};

const finalSceneDuration = (scenePlan) => {
  const scenes = Array.isArray(scenePlan?.scenes) ? scenePlan.scenes : [];
  const finalScene = scenes.at(-1);
  const duration = Number(finalScene?.end_sec);
  return Number.isFinite(duration) ? Number(duration.toFixed(3)) : 0;
};

const buildSummary = ({outputPath, rankedStories, scenePlan, scriptDraft}) => {
  const stories = Array.isArray(rankedStories?.stories) ? rankedStories.stories : [];
  const topStory = stories[0];
  const candidateCount = rankedStories?.input_count ?? stories.length;
  const acceptedCount = rankedStories?.eligible_count ?? stories.length;
  const rejectedCount = rankedStories?.filtered_out_count ?? Math.max(candidateCount - acceptedCount, 0);

  return [
    "MVP v3 dry-run summary",
    `candidate_count: ${candidateCount}`,
    `accepted_count: ${acceptedCount}`,
    `rejected_count: ${rejectedCount}`,
    `top_story: ${topStory?.title ?? "(none)"}`,
    `script_sections: ${Array.isArray(scriptDraft?.sections) ? scriptDraft.sections.length : 0}`,
    `scenes: ${Array.isArray(scenePlan?.scenes) ? scenePlan.scenes.length : 0}`,
    `duration_seconds: ${finalSceneDuration(scenePlan)}`,
    `output_path: ${outputPath}`,
    "citation_status: ok",
  ].join("\n");
};

const prepareFixtureArtifacts = (workspacePaths) => {
  ensureParentDir(workspacePaths.rankedStories);
  copyFileSync(path.resolve(FIXTURE_RANKED_STORIES_PATH), workspacePaths.rankedStories);
  runNodeScript(
    "scripts/generate-script-draft.mjs",
    ["--input", workspacePaths.rankedStories, "--output", workspacePaths.scriptDraft],
    "generate fixture ScriptDraft",
  );
  runNodeScript(
    "scripts/generate-scene-plan.mjs",
    ["--input", workspacePaths.scriptDraft, "--output", workspacePaths.scenePlan],
    "generate fixture ScenePlan",
  );
};

const runFixturePipeline = (options, workspacePaths) => {
  prepareFixtureArtifacts(workspacePaths);

  if (!options.skipVoice) {
    runCommand(
      "venv\\Scripts\\python.exe",
      [
        "-m",
        "pipelines.voice.script_draft_text",
        "--script-draft",
        workspacePaths.scriptDraft,
        "--output",
        workspacePaths.voiceText,
        "--pronunciation-dictionary",
        "config/pronunciation.json",
      ],
      "generate fixture voice text",
    );
    runCommand(
      "venv\\Scripts\\python.exe",
      [
        "-m",
        "pipelines.voice.edge_tts",
        "--text-file",
        workspacePaths.voiceText,
        "--output",
        workspacePaths.voiceAudio,
        "--srt-output",
        workspacePaths.voiceSrt,
        "--rate",
        "+0%",
      ],
      "generate fixture voice",
    );
    runNodeScript(
      "scripts/align-scene-plan-to-srt.mjs",
      [
        "--script-draft",
        workspacePaths.scriptDraft,
        "--scene-plan",
        workspacePaths.scenePlan,
        "--srt",
        workspacePaths.voiceSrt,
        "--output",
        workspacePaths.scenePlan,
      ],
      "align fixture scene timing",
    );
    runNodeScript(
      "scripts/check-subtitle-overflow.mjs",
      [
        "--scene-plan",
        workspacePaths.scenePlan,
        "--srt",
        workspacePaths.voiceSrt,
        "--report-output",
        workspacePaths.subtitleOverflowReport,
      ],
      "check fixture subtitle overflow",
    );
  }
};

const runRealPipeline = () => {
  runCommand(
    "powershell",
    ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "scripts\\run-worker.ps1", "-Once"],
    "crawl/filter ingestion",
  );
  runCommand(
    "venv\\Scripts\\python.exe",
    [
      "-m",
      "crawling_agent.ranking",
      "--strategy",
      "llm",
      "--top",
      "3",
      "--candidate-limit",
      "10",
      "--llm-timeout-seconds",
      "120",
      "--output",
      "data/ranked-stories/latest.json",
      "--preview-output",
      "data/ranked-stories/preview.md",
    ],
    "rank stories",
  );
  runNodeScript("scripts/generate-script-draft-llm.mjs", [], "generate ScriptDraft");
  runNodeScript(
    "scripts/generate-scene-plan-llm.mjs",
    ["--preview-output", "data/scene-plans/preview.md"],
    "generate ScenePlan",
  );
  runCommand(
    "venv\\Scripts\\python.exe",
    [
      "-m",
      "pipelines.voice.script_draft_text",
      "--pronunciation-dictionary",
      "config/pronunciation.json",
    ],
    "generate voice text",
  );
  runCommand(
    "venv\\Scripts\\python.exe",
    [
      "-m",
      "pipelines.voice.edge_tts",
      "--text-file",
      "data/voice-renders/latest.txt",
      "--output",
      "data/voice-renders/latest.mp3",
      "--srt-output",
      "data/voice-renders/latest.srt",
      "--rate",
      "+0%",
    ],
    "generate voice and SRT",
  );
  runNodeScript("scripts/align-scene-plan-to-srt.mjs", [], "align scene timing");
  runNodeScript(
    "scripts/check-subtitle-overflow.mjs",
    ["--report-output", "data/voice-renders/subtitle-overflow-report.md"],
    "check subtitle overflow",
  );
};

const runRender = (options, workspacePaths) => {
  runNodeScript(
    "scripts/export-mvp-render.mjs",
    [
      "--preset",
      options.renderPreset,
      "--audio",
      workspacePaths.voiceAudio,
      "--srt",
      workspacePaths.voiceSrt,
      "--scene-plan",
      workspacePaths.scenePlan,
      "--script-draft",
      workspacePaths.scriptDraft,
      "--ranked-stories",
      workspacePaths.rankedStories,
      "--out-dir",
      workspacePaths.renderDir,
    ],
    "export MVP render",
  );
};

const main = () => {
  const options = parseArgs(process.argv.slice(2));
  const workspacePaths = pathsForWorkspace(options.workspace);
  const outputPath = path.join(workspacePaths.renderDir, "daily-tech-news-short.mp4");

  if (!options.validateOnly) {
    if (options.fixture) {
      runFixturePipeline(options, workspacePaths);
    } else {
      runRealPipeline();
    }
  }

  const validatedArtifacts = validateCitations({
    rankedStoriesPath: workspacePaths.rankedStories,
    scenePlanPath: workspacePaths.scenePlan,
    scriptDraftPath: workspacePaths.scriptDraft,
  });

  if (!options.skipRender && !options.validateOnly) {
    if (!existsSync(workspacePaths.voiceAudio)) {
      throw new Error(`Voice audio not found before render: ${workspacePaths.voiceAudio}`);
    }
    runRender(options, workspacePaths);
  }

  console.log(buildSummary({...validatedArtifacts, outputPath}));
};

try {
  main();
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exit(1);
}
