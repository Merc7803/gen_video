import {existsSync, readFileSync} from "node:fs";
import path from "node:path";

const readJsonIfExists = (filePath) => {
  if (!filePath || !existsSync(filePath)) {
    return null;
  }

  return JSON.parse(readFileSync(filePath, "utf-8"));
};

const toRelativePath = (filePath) => path.relative(process.cwd(), filePath).replaceAll("\\", "/");

const normalizeStoryId = (story) => {
  if (!story || typeof story !== "object") {
    return null;
  }

  if (story.story_id) {
    return String(story.story_id);
  }

  if (story.id) {
    return String(story.id);
  }

  if (story.article_id !== undefined && story.article_id !== null) {
    return `story_${story.article_id}`;
  }

  return null;
};

const firstStoryIdFromScript = (scriptDraft) => {
  const sectionStoryId = scriptDraft?.sections?.find((section) => section?.story_id)?.story_id;

  if (sectionStoryId) {
    return String(sectionStoryId);
  }

  return null;
};

const findRankedStory = (rankedStories, storyId) => {
  const stories = Array.isArray(rankedStories)
    ? rankedStories
    : Array.isArray(rankedStories?.stories)
      ? rankedStories.stories
      : [];

  return stories.find((story) => normalizeStoryId(story) === storyId) ?? stories[0] ?? null;
};

const sourceLinksFrom = (scriptDraft, story) => {
  const links = new Set();

  for (const link of scriptDraft?.source_links ?? []) {
    if (typeof link === "string" && link) {
      links.add(link);
    }
  }

  if (typeof story?.url === "string" && story.url) {
    links.add(story.url);
  }

  for (const citation of story?.citations ?? []) {
    if (typeof citation?.url === "string" && citation.url) {
      links.add(citation.url);
    }
  }

  for (const claim of story?.claims ?? []) {
    for (const citation of claim?.citations ?? []) {
      if (typeof citation?.url === "string" && citation.url) {
        links.add(citation.url);
      }
    }
  }

  return [...links];
};

export const buildRenderMetadata = ({
  artifacts,
  assetManifestChecksum,
  assetManifestPath,
  audioPath,
  compositionId,
  durationInFrames,
  rankedStoriesPath,
  renderSettings,
  renderBundlePath,
  scenePlanPath,
  scriptDraftPath,
  srtPath,
}) => {
  const scriptDraft = readJsonIfExists(scriptDraftPath);
  const scenePlan = readJsonIfExists(scenePlanPath);
  const renderBundle = readJsonIfExists(renderBundlePath);
  const rankedStories = readJsonIfExists(rankedStoriesPath);
  const scriptStoryId = firstStoryIdFromScript(scriptDraft);
  const rankedStory = findRankedStory(rankedStories, scriptStoryId);
  const storyId = scriptStoryId ?? normalizeStoryId(rankedStory);
  const durationSeconds = durationInFrames / renderSettings.fps;

  return {
    exportedAt: new Date().toISOString(),
    compositionId,
    fps: renderSettings.fps,
    width: renderSettings.width,
    height: renderSettings.height,
    durationInFrames,
    durationSeconds,
    thumbnailFrame: renderSettings.thumbnailFrame,
    story: {
      id: storyId,
      article_id: rankedStory?.article_id ?? null,
      title: rankedStory?.title ?? null,
      source_id: rankedStory?.source_id ?? null,
      source_links: sourceLinksFrom(scriptDraft, rankedStory),
    },
    script: {
      script_id: scriptDraft?.script_id ?? scenePlan?.script_id ?? null,
      path: toRelativePath(scriptDraftPath),
    },
    scene_plan: {
      scene_plan_id:
        renderBundle?.artifact_ids?.scene_plan_id ?? scenePlan?.scene_plan_id ?? null,
      path: toRelativePath(scenePlanPath),
    },
    render_bundle: {
      render_bundle_id: renderBundle?.render_bundle_id ?? null,
      path: renderBundlePath ? toRelativePath(renderBundlePath) : null,
      warnings: renderBundle?.warnings ?? [],
    },
    inputs: {
      story_brief_id: renderBundle?.artifact_ids?.story_brief_id ?? null,
      script_id: renderBundle?.artifact_ids?.script_id ?? scriptDraft?.script_id ?? null,
      critique_id: renderBundle?.artifact_ids?.critique_id ?? null,
      scene_plan_id: renderBundle?.artifact_ids?.scene_plan_id ?? scenePlan?.scene_plan_id ?? null,
      visual_plan_id: renderBundle?.artifact_ids?.visual_plan_id ?? null,
      asset_manifest_run_id: renderBundle?.artifact_ids?.asset_manifest_run_id ?? null,
    },
    asset_manifest: {
      path: assetManifestPath ? toRelativePath(assetManifestPath) : null,
      checksum_sha256: assetManifestChecksum ?? null,
    },
    render_settings: renderSettings,
    artifacts,
    sourceAudio: audioPath.replaceAll("\\", "/"),
    sourceScenePlan: scenePlanPath?.replaceAll("\\", "/") ?? null,
    sourceRenderBundle: renderBundlePath?.replaceAll("\\", "/") ?? null,
    sourceSrt: srtPath.replaceAll("\\", "/"),
  };
};

export const renderPathForMetadata = toRelativePath;
