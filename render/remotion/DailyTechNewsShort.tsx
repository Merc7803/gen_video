import {AbsoluteFill, Sequence, interpolate, useCurrentFrame} from "remotion";
import {BurnedInSubtitle} from "./BurnedInSubtitle";
import type {DailyTechNewsScene, DailyTechNewsShortProps} from "./types";

type SceneCardProps = {
  scene: DailyTechNewsScene;
  title: string;
};

const SceneCard = ({scene, title}: SceneCardProps) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, 24], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const translateY = interpolate(frame, [0, 24], [32, 0], {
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
          {title}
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

export const DailyTechNewsShort = ({
  title,
  scenes,
  subtitleCues,
}: DailyTechNewsShortProps) => {
  return (
    <AbsoluteFill style={{backgroundColor: "#08111f"}}>
      {scenes.map((scene) => (
        <Sequence
          durationInFrames={scene.durationInFrames}
          from={scene.startFrame}
          key={scene.id}
          name={scene.id}
        >
          <SceneCard scene={scene} title={title} />
        </Sequence>
      ))}
      <BurnedInSubtitle subtitleCues={subtitleCues} />
    </AbsoluteFill>
  );
};
