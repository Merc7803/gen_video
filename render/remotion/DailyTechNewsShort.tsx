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
import {RenderVisual} from "./RenderVisual";
import type {RenderBundle} from "./renderBundleProps";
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
  const transitionOffset = scene.transition === "slide_left" ? 42 : 0;
  const transitionOpacity = scene.transition === "crossfade" ? opacity : 1;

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
      <RenderVisual motion={scene.motion} visual={scene.visual} />
      <div
        style={{
          opacity: opacity * transitionOpacity,
          position: "relative",
          transform: `translate(${transitionOffset * (1 - opacity)}px, ${translateY}px)`,
          zIndex: 10,
        }}
      >
        <HeadlineBlock body={scene.body} headline={scene.headline} title={title} />
      </div>
      <SourceCard sourceCard={scene.sourceCard} />
    </AbsoluteFill>
  );
};

export const DailyTechNewsShort = (
  rawProps: DailyTechNewsShortProps | ScenePlan | RenderBundle,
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
