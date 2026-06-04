import type {DailyTechNewsShortProps} from "./types";

export const DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS: DailyTechNewsShortProps = {
  title: "Daily Tech News Short",
  subtitleCues: [
    {
      startFrame: 24,
      durationInFrames: 120,
      text: "3 tin Speech AI va Conversational AI dang chu y hom nay.",
    },
    {
      startFrame: 240,
      durationInFrames: 180,
      text: "Speech AI dang cai thien do tu nhien va toc do phan hoi.",
    },
    {
      startFrame: 840,
      durationInFrames: 180,
      text: "Conversational AI dang tien toi cac workflow co ngu canh.",
    },
    {
      startFrame: 1440,
      durationInFrames: 150,
      text: "Tom tat nhanh: render MVP da san sang noi voi scene plan.",
    },
  ],
  scenes: [
    {
      id: "hook",
      startFrame: 0,
      durationInFrames: 180,
      headline: "AI Voice News",
      body: "3 tin Speech AI va Conversational AI dang chu y hom nay.",
    },
    {
      id: "story_01",
      startFrame: 180,
      durationInFrames: 600,
      headline: "Speech AI",
      body: "Cac mo hinh giong noi moi dang cai thien do tu nhien va toc do phan hoi.",
      sourceCard: {
        label: "Nguon: ranked stories",
        url: "local://data/ranked-stories/latest.json",
      },
    },
    {
      id: "story_02",
      startFrame: 780,
      durationInFrames: 600,
      headline: "Conversational AI",
      body: "Tro ly hoi thoai dang chuyen tu hoi dap don gian sang workflow co ngu canh.",
      sourceCard: {
        label: "Nguon: ranked stories",
        url: "local://data/ranked-stories/latest.json",
      },
    },
    {
      id: "outro",
      startFrame: 1380,
      durationInFrames: 420,
      headline: "Tom tat nhanh",
      body: "MVP render bang Remotion, san sang noi voi scene plan that o buoc tiep theo.",
    },
  ],
};

export const DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES =
  DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS.scenes.reduce(
    (maxFrame, scene) => Math.max(maxFrame, scene.startFrame + scene.durationInFrames),
    0,
  );
