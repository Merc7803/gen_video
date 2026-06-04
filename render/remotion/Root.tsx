import {Composition} from "remotion";
import {DailyTechNewsShort} from "./DailyTechNewsShort";
import {
  getDailyTechNewsShortDurationInFrames,
  loadScenePlanProps,
} from "./scenePlanProps";

const scenePlanProps = loadScenePlanProps();
const scenePlanDurationInFrames =
  getDailyTechNewsShortDurationInFrames(scenePlanProps);

export const RemotionRoot = () => {
  return (
    <Composition
      component={DailyTechNewsShort}
      defaultProps={scenePlanProps}
      durationInFrames={scenePlanDurationInFrames}
      fps={30}
      height={1920}
      id="DailyTechNewsShort"
      width={1080}
    />
  );
};
