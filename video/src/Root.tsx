import { Composition } from "remotion";
import { DemoVideo } from "./Video";

// 1810 frames of scenes minus 7 cross-fades of 15 frames = 1705 frames (~57 s).
export const RemotionRoot: React.FC = () => (
  <Composition id="InterimAgentsDemo" component={DemoVideo} durationInFrames={1705} fps={30} width={1920} height={1080} />
);
