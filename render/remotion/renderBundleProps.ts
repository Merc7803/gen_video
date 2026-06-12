import type {
  DailyTechNewsScene,
  DailyTechNewsShortProps,
  SceneVisual,
  SourceCard,
  SubtitleCue,
} from "./types";

type RenderBundleVisual = {
  type?: unknown;
  intent?: unknown;
  public_path?: unknown;
  fallback_type?: unknown;
};

type RenderBundleSourceCard = {
  label?: unknown;
  url?: unknown;
  position?: unknown;
};

type RenderBundleScene = {
  scene_id?: unknown;
  start_sec?: unknown;
  end_sec?: unknown;
  subtitle_text?: unknown;
  on_screen_text?: unknown;
  visual?: RenderBundleVisual;
  source_card?: RenderBundleSourceCard | null;
  transition?: unknown;
  motion?: unknown;
};

export type RenderBundle = {
  render_bundle_id?: unknown;
  video_format?: {fps?: unknown};
  scenes?: unknown;
};

const text = (value: unknown): string => (typeof value === "string" ? value.trim() : "");

const number = (value: unknown, name: string): number => {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    throw new Error(`RenderBundle field ${name} must be a finite number`);
  }
  return value;
};

const mapSourceCard = (sourceCard?: RenderBundleSourceCard | null): SourceCard | undefined => {
  if (!sourceCard) {
    return undefined;
  }
  const label = text(sourceCard.label);
  const url = text(sourceCard.url);
  if (!label || !url) {
    throw new Error("RenderBundle source_card must include label and url");
  }
  return {
    label,
    url,
    position: sourceCard.position === "top_safe" ? "top_safe" : "bottom_safe",
  };
};

const mapVisual = (visual?: RenderBundleVisual): SceneVisual | undefined => {
  const type = text(visual?.type) as SceneVisual["type"];
  if (!type) {
    return undefined;
  }
  return {
    type,
    intent: text(visual?.intent),
    publicPath: text(visual?.public_path) || undefined,
    fallbackType: text(visual?.fallback_type) || "typography",
  };
};

const mapScene = (scene: RenderBundleScene, fps: number, index: number): DailyTechNewsScene => {
  const startSec = number(scene.start_sec, `scenes[${index}].start_sec`);
  const endSec = number(scene.end_sec, `scenes[${index}].end_sec`);
  if (endSec <= startSec) {
    throw new Error(`RenderBundle scenes[${index}] end_sec must be greater than start_sec`);
  }
  const onScreenText = Array.isArray(scene.on_screen_text) ? scene.on_screen_text : [];
  const body = text(scene.subtitle_text);
  return {
    id: text(scene.scene_id) || `scene_${index + 1}`,
    startFrame: Math.round(startSec * fps),
    durationInFrames: Math.max(1, Math.round((endSec - startSec) * fps)),
    headline: text(onScreenText[0]) || `Scene ${index + 1}`,
    body,
    sourceCard: mapSourceCard(scene.source_card),
    visual: mapVisual(scene.visual),
    transition: text(scene.transition) || "fade",
    motion: text(scene.motion) || "slow_zoom",
  };
};

export const isRenderBundleProps = (value: unknown): value is RenderBundle =>
  typeof value === "object" &&
  value !== null &&
  "render_bundle_id" in value &&
  Array.isArray((value as RenderBundle).scenes);

export const renderBundleToDailyTechNewsShortProps = (
  renderBundle: RenderBundle,
): DailyTechNewsShortProps => {
  const fpsValue = renderBundle.video_format?.fps;
  const fps = typeof fpsValue === "number" && Number.isFinite(fpsValue) ? fpsValue : 30;
  if (!Array.isArray(renderBundle.scenes) || renderBundle.scenes.length === 0) {
    throw new Error("RenderBundle must include at least one scene");
  }
  const scenes = renderBundle.scenes.map((scene, index) => {
    if (typeof scene !== "object" || scene === null) {
      throw new Error(`RenderBundle scenes[${index}] must be an object`);
    }
    return mapScene(scene as RenderBundleScene, fps, index);
  });
  const subtitleCues: SubtitleCue[] = scenes.map((scene) => ({
    startFrame: scene.startFrame,
    durationInFrames: scene.durationInFrames,
    text: scene.body,
  }));
  return {
    title: "Bản tin AI hôm nay",
    audioSrc: "mvp/latest.mp3",
    scenes,
    subtitleCues,
  };
};

