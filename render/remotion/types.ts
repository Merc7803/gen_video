export type SourceCard = {
  label: string;
  url: string;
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
};

export type DailyTechNewsShortProps = {
  title: string;
  scenes: DailyTechNewsScene[];
  audioSrc?: string;
  subtitleCues?: SubtitleCue[];
};
