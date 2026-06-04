import {Composition} from "remotion";
import {DailyTechNewsShort} from "./DailyTechNewsShort";

export const RemotionRoot = () => {
  return (
    <Composition
      component={DailyTechNewsShort}
      durationInFrames={1800}
      fps={30}
      height={1920}
      id="DailyTechNewsShort"
      width={1080}
    />
  );
};
