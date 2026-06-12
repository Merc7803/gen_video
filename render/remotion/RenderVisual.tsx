import {AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame} from "remotion";
import type {SceneVisual} from "./types";

type RenderVisualProps = {
  motion?: string;
  visual?: SceneVisual;
};

export const RenderVisual = ({motion = "slow_zoom", visual}: RenderVisualProps) => {
  const frame = useCurrentFrame();
  const progress = interpolate(frame, [0, 180], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const transform =
    motion === "gentle_pan_left"
      ? `scale(1.08) translateX(${-24 * progress}px)`
      : motion === "gentle_pan_right"
        ? `scale(1.08) translateX(${24 * progress}px)`
        : motion === "float_up"
          ? `scale(1.04) translateY(${-20 * progress}px)`
          : `scale(${1 + 0.08 * progress})`;

  if (visual?.publicPath) {
    return (
      <AbsoluteFill style={{overflow: "hidden"}}>
        <Img
          src={staticFile(visual.publicPath)}
          style={{height: "100%", objectFit: "cover", transform, width: "100%"}}
        />
        <AbsoluteFill
          style={{background: "linear-gradient(180deg, rgba(8,17,31,0.18), rgba(8,17,31,0.82))"}}
        />
      </AbsoluteFill>
    );
  }

  return (
    <AbsoluteFill
      style={{
        background:
          visual?.type === "chart"
            ? "linear-gradient(150deg, #082f49, #1e3a8a)"
            : "radial-gradient(circle at 30% 20%, #312e81, #08111f 65%)",
        transform,
      }}
    />
  );
};

