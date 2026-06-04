export type SourceCard = {
  label: string;
  url: string;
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
};
