import { Composition } from "remotion";
import { DemoVideo } from "./Video";

// 2405 frames of scenes minus 7 cross-fades of 15 frames = 2300 frames (~77 s).
export const RemotionRoot: React.FC = () => (
  <Composition id="InterimAgentsDemo" component={DemoVideo} durationInFrames={2300} fps={30} width={1920} height={1080} />
);
