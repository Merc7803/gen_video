import type {SourceCard as SourceCardData} from "./types";

type SourceCardProps = {
  sourceCard?: SourceCardData;
};

export const SourceCard = ({sourceCard}: SourceCardProps) => {
  if (!sourceCard) {
    return null;
  }
  const isTop = sourceCard.position === "top_safe";
  const isBottom = sourceCard.position === "bottom_safe" || !sourceCard.position;

  return (
    <div
      style={{
        border: "2px solid rgba(255,255,255,0.35)",
        borderRadius: 24,
        bottom: isBottom ? 72 : undefined,
        fontSize: 28,
        left: 72,
        maxWidth: 720,
        padding: "20px 24px",
        position: "absolute",
        right: isTop ? 72 : undefined,
        top: isTop ? 72 : undefined,
        zIndex: 30,
      }}
    >
      {sourceCard.label}
    </div>
  );
};
