import type {DailyTechNewsShortProps} from "./types";

export const DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS: DailyTechNewsShortProps = {
  title: "Bản tin AI hằng ngày",
  subtitleCues: [
    {
      startFrame: 24,
      durationInFrames: 120,
      text: "3 tin Speech AI và Conversational AI đáng chú ý hôm nay.",
    },
    {
      startFrame: 240,
      durationInFrames: 180,
      text: "Speech AI đang cải thiện độ tự nhiên và tốc độ phản hồi.",
    },
    {
      startFrame: 840,
      durationInFrames: 180,
      text: "Conversational AI đang tiến tới các workflow có ngữ cảnh.",
    },
    {
      startFrame: 1440,
      durationInFrames: 150,
      text: "Tóm tắt nhanh: bản render MVP đã sẵn sàng nối với scene plan.",
    },
  ],
  scenes: [
    {
      id: "hook",
      startFrame: 0,
      durationInFrames: 180,
      headline: "Bản tin AI giọng nói",
      body: "3 tin Speech AI và Conversational AI đáng chú ý hôm nay.",
    },
    {
      id: "story_01",
      startFrame: 180,
      durationInFrames: 600,
      headline: "Speech AI",
      body: "Các mô hình giọng nói mới đang cải thiện độ tự nhiên và tốc độ phản hồi.",
      sourceCard: {
        label: "Nguồn: ranked stories",
        url: "local://data/ranked-stories/latest.json",
      },
    },
    {
      id: "story_02",
      startFrame: 780,
      durationInFrames: 600,
      headline: "Conversational AI",
      body: "Trợ lý hội thoại đang chuyển từ hỏi đáp đơn giản sang workflow có ngữ cảnh.",
      sourceCard: {
        label: "Nguồn: ranked stories",
        url: "local://data/ranked-stories/latest.json",
      },
    },
    {
      id: "outro",
      startFrame: 1380,
      durationInFrames: 420,
      headline: "Tóm tắt nhanh",
      body: "MVP render bằng Remotion, sẵn sàng nối với scene plan thật ở bước tiếp theo.",
    },
  ],
};

export const DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES =
  DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS.scenes.reduce(
    (maxFrame, scene) => Math.max(maxFrame, scene.startFrame + scene.durationInFrames),
    0,
  );
