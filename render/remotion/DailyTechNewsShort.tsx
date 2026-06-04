import {
  AbsoluteFill,
  Audio,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
} from "remotion";
import {BurnedInSubtitle} from "./BurnedInSubtitle";
import {HeadlineBlock} from "./HeadlineBlock";
import {SourceCard} from "./SourceCard";
import {
  normalizeDailyTechNewsShortProps,
  type ScenePlan,
} from "./scenePlanProps";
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

export const DailyTechNewsShort = (
  rawProps: DailyTechNewsShortProps | ScenePlan,
) => {
  const props = normalizeDailyTechNewsShortProps(rawProps);
  return (
    <AbsoluteFill style={{backgroundColor: "#08111f"}}>
      {props.audioSrc ? <Audio src={staticFile(props.audioSrc)} /> : null}
      {props.scenes.map((scene) => (
        <Sequence
          durationInFrames={scene.durationInFrames}
          from={scene.startFrame}
          key={scene.id}
          name={scene.id}
        >
          <SceneCard scene={scene} title={props.title} />
        </Sequence>
      ))}
      <BurnedInSubtitle subtitleCues={props.subtitleCues} />
    </AbsoluteFill>
  );
};
