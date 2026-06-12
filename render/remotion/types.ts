export type SourceCard = {
  label: string;
  url: string;
  position?: "bottom_safe" | "top_safe";
};

export type SceneVisual = {
  type: "ai_image" | "png" | "svg" | "chart" | "typography" | "motion_graphic";
  intent: string;
  publicPath?: string;
  fallbackType: string;
};

export type SubtitleCue = {
  startFrame: number;
  durationInFrames: number;
  text: string;
};

export type DailyTechNewsScene = {
  id: string;
  startFrame: number;
  durationInFrames: number;
  headline: string;
  body: string;
  sourceCard?: SourceCard;
  visual?: SceneVisual;
  transition?: string;
  motion?: string;
};

export type DailyTechNewsShortProps = {
  title: string;
  scenes: DailyTechNewsScene[];
  audioSrc?: string;
  subtitleCues?: SubtitleCue[];
};
