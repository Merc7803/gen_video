import {Composition} from "remotion";
import {DailyTechNewsShort} from "./DailyTechNewsShort";
import {
  DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES,
  DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS,
} from "./defaultScenes";

export const RemotionRoot = () => {
  return (
    <Composition
      component={DailyTechNewsShort}
      defaultProps={DEFAULT_DAILY_TECH_NEWS_SHORT_PROPS}
      durationInFrames={DAILY_TECH_NEWS_SHORT_DURATION_IN_FRAMES}
      fps={30}
      height={1920}
      id="DailyTechNewsShort"
      width={1080}
    />
  );
};
