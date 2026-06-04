type HeadlineBlockProps = {
  body: string;
  headline: string;
  title: string;
};

export const HeadlineBlock = ({body, headline, title}: HeadlineBlockProps) => {
  return (
    <>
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
        {headline}
      </h1>
      <p
        style={{
          fontSize: 48,
          lineHeight: 1.25,
          margin: 0,
        }}
      >
        {body}
      </p>
    </>
  );
};
