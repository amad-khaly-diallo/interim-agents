import { Composition } from "remotion";
import { DemoVideo } from "./Video";

// 8 scenes, 2170 frames (~72 s), no voice-over.
export const RemotionRoot: React.FC = () => (
  <Composition id="InterimAgentsDemo" component={DemoVideo} durationInFrames={2170} fps={30} width={1920} height={1080} />
);
