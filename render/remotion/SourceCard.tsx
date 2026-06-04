import type {SourceCard as SourceCardData} from "./types";

type SourceCardProps = {
  sourceCard?: SourceCardData;
};

export const SourceCard = ({sourceCard}: SourceCardProps) => {
  if (!sourceCard) {
    return null;
  }

  return (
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
      {sourceCard.label}
    </div>
  );
};
