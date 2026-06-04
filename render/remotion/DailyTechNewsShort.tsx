import {AbsoluteFill, Sequence, interpolate, useCurrentFrame} from "remotion";
import {BurnedInSubtitle} from "./BurnedInSubtitle";
import {HeadlineBlock} from "./HeadlineBlock";
import {SourceCard} from "./SourceCard";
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
        <HeadlineBlock body={scene.body} headline={scene.headline} title={title} />
      </div>
      <SourceCard sourceCard={scene.sourceCard} />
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
