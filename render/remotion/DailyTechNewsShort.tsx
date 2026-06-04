import {AbsoluteFill, Sequence, interpolate, useCurrentFrame} from "remotion";
import type {DemoScene} from "./types";

const demoScenes: DemoScene[] = [
  {
    id: "hook",
    startFrame: 0,
    durationInFrames: 180,
    headline: "AI Voice News",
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
];

type SceneCardProps = {
  scene: DemoScene;
};

const SceneCard = ({scene}: SceneCardProps) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [scene.startFrame, scene.startFrame + 24], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const translateY = interpolate(frame, [scene.startFrame, scene.startFrame + 24], [32, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        background: "linear-gradient(160deg, #08111f 0%, #111827 50%, #312e81 100%)",
        color: "white",
        fontFamily: "Arial, sans-serif",
        justifyContent: "center",
        padding: 96,
      }}
    >
      <div
        style={{
          opacity,
          transform: `translateY(${translateY}px)`,
        }}
      >
        <div
          style={{
            color: "#7dd3fc",
            fontSize: 42,
            fontWeight: 700,
            letterSpacing: 4,
            marginBottom: 32,
            textTransform: "uppercase",
          }}
        >
          Daily Tech News Short
        </div>
        <h1
          style={{
            fontSize: 96,
            lineHeight: 1,
            margin: "0 0 40px",
          }}
        >
          {scene.headline}
        </h1>
        <p
          style={{
            fontSize: 48,
            lineHeight: 1.25,
            margin: 0,
          }}
        >
          {scene.body}
        </p>
        {scene.sourceCard ? (
          <div
            style={{
              border: "2px solid rgba(255,255,255,0.35)",
              borderRadius: 24,
              bottom: 96,
              fontSize: 28,
              left: 96,
              padding: "20px 24px",
              position: "absolute",
              right: 96,
            }}
          >
            {scene.sourceCard.label}
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
};

export const DailyTechNewsShort = () => {
  return (
    <AbsoluteFill style={{backgroundColor: "#08111f"}}>
      {demoScenes.map((scene) => (
        <Sequence
          durationInFrames={scene.durationInFrames}
          from={scene.startFrame}
          key={scene.id}
          name={scene.id}
        >
          <SceneCard scene={scene} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
