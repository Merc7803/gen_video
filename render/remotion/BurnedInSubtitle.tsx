import {interpolate, useCurrentFrame} from "remotion";
import type {SubtitleCue} from "./types";

type BurnedInSubtitleProps = {
  subtitleCues?: SubtitleCue[];
};

export const BurnedInSubtitle = ({subtitleCues = []}: BurnedInSubtitleProps) => {
  const currentFrame = useCurrentFrame();
  const activeCue = subtitleCues.find(
    (cue) =>
      currentFrame >= cue.startFrame &&
      currentFrame < cue.startFrame + cue.durationInFrames,
  );

  if (!activeCue) {
    return null;
  }

  const cueFrame = currentFrame - activeCue.startFrame;
  const opacity = interpolate(cueFrame, [0, 8], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

  return (
    <div
      style={{
        alignItems: "center",
        bottom: 260,
        display: "flex",
        justifyContent: "center",
        left: 72,
        opacity,
        position: "absolute",
        right: 72,
        zIndex: 20,
      }}
    >
      <div
        style={{
          backgroundColor: "rgba(8, 17, 31, 0.82)",
          borderRadius: 28,
          boxShadow: "0 16px 48px rgba(0,0,0,0.32)",
          color: "white",
          fontFamily: "Arial, sans-serif",
          fontSize: 42,
          fontWeight: 700,
          lineHeight: 1.25,
          maxWidth: "100%",
          padding: "22px 30px",
          textAlign: "center",
          textShadow: "0 2px 12px rgba(0,0,0,0.55)",
        }}
      >
        {activeCue.text}
      </div>
    </div>
  );
};
