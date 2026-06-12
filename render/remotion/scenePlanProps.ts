import latestScenePlan from "../../data/scene-plans/latest.json";
import type {
  DailyTechNewsScene,
  DailyTechNewsShortProps,
  SourceCard,
  SubtitleCue,
} from "./types";
import {
  isRenderBundleProps,
  renderBundleToDailyTechNewsShortProps,
  type RenderBundle,
} from "./renderBundleProps";

export const DEFAULT_SCENE_PLAN_PATH = "data/scene-plans/latest.json";
export const DEFAULT_AUDIO_SRC = "mvp/latest.mp3";

type ScenePlanSourceCard = {
  label?: unknown;
  url?: unknown;
};

type ScenePlanScene = {
  scene_id?: unknown;
  start_sec?: unknown;
  end_sec?: unknown;
  on_screen_text?: unknown;
  subtitle_text?: unknown;
  source_card?: ScenePlanSourceCard | null;
};

export type ScenePlan = {
  video_format?: {
    fps?: unknown;
  };
  scenes?: unknown;
};

const toText = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

const toNumber = (value: unknown, fieldName: string): number => {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`ScenePlan field ${fieldName} must be a finite number`);
  }
  return value;
};

const mapSourceCard = (sourceCard: ScenePlanSourceCard | null | undefined): SourceCard | undefined => {
  if (sourceCard == null) {
    return undefined;
  }

  const label = toText(sourceCard.label);
  const url = toText(sourceCard.url);
  if (!label || !url) {
    throw new Error("ScenePlan source_card must include label and url when set");
  }
  return {label, url};
};

const mapScene = (
  scene: ScenePlanScene,
  fps: number,
  index: number,
): DailyTechNewsScene => {
  const startSec = toNumber(scene.start_sec, `scenes[${index}].start_sec`);
  const endSec = toNumber(scene.end_sec, `scenes[${index}].end_sec`);
  if (endSec <= startSec) {
    throw new Error(`ScenePlan scenes[${index}] end_sec must be greater than start_sec`);
  }

  const onScreenText = Array.isArray(scene.on_screen_text) ? scene.on_screen_text : [];
  const headline = toText(onScreenText[0]) || `Scene ${index + 1}`;
  const body = toText(scene.subtitle_text);
  if (!body) {
    throw new Error(`ScenePlan scenes[${index}] subtitle_text must not be empty`);
  }

  return {
    id: toText(scene.scene_id) || `scene_${index + 1}`,
    startFrame: Math.round(startSec * fps),
    durationInFrames: Math.max(1, Math.round((endSec - startSec) * fps)),
    headline,
    body,
    sourceCard: mapSourceCard(scene.source_card),
  };
};

export const scenePlanToDailyTechNewsShortProps = (
  scenePlan: ScenePlan,
): DailyTechNewsShortProps => {
  const fpsValue = scenePlan.video_format?.fps;
  const fps = typeof fpsValue === "number" && Number.isFinite(fpsValue) ? fpsValue : 30;

  if (!Array.isArray(scenePlan.scenes) || scenePlan.scenes.length === 0) {
    throw new Error("ScenePlan must include at least one scene");
  }

  const scenes = scenePlan.scenes.map((scene, index) => {
    if (typeof scene !== "object" || scene == null) {
      throw new Error(`ScenePlan scenes[${index}] must be an object`);
    }
    return mapScene(scene as ScenePlanScene, fps, index);
  });

  const subtitleCues: SubtitleCue[] = scenes.map((scene) => ({
    startFrame: scene.startFrame,
    durationInFrames: scene.durationInFrames,
    text: scene.body,
  }));

  return {
    title: "Bản tin AI hôm nay",
    audioSrc: DEFAULT_AUDIO_SRC,
    scenes,
    subtitleCues,
  };
};

export const getDailyTechNewsShortDurationInFrames = (
  props: DailyTechNewsShortProps,
): number =>
  props.scenes.reduce(
    (maxFrame, scene) => Math.max(maxFrame, scene.startFrame + scene.durationInFrames),
    0,
  );

export const isScenePlanProps = (value: unknown): value is ScenePlan =>
  typeof value === "object" &&
  value !== null &&
  Array.isArray((value as ScenePlan).scenes) &&
  "scene_plan_id" in value;

export const normalizeDailyTechNewsShortProps = (
  props: DailyTechNewsShortProps | ScenePlan | RenderBundle,
): DailyTechNewsShortProps => {
  if (isRenderBundleProps(props)) {
    return renderBundleToDailyTechNewsShortProps(props);
  }
  if (isScenePlanProps(props)) {
    return scenePlanToDailyTechNewsShortProps(props);
  }
  return props;
};

export const loadScenePlanProps = (
  scenePlanPath = DEFAULT_SCENE_PLAN_PATH,
): DailyTechNewsShortProps => {
  if (scenePlanPath !== DEFAULT_SCENE_PLAN_PATH) {
    throw new Error(
      `Remotion bundle only supports ${DEFAULT_SCENE_PLAN_PATH}; received ${scenePlanPath}`,
    );
  }

  return scenePlanToDailyTechNewsShortProps(latestScenePlan as ScenePlan);
};
