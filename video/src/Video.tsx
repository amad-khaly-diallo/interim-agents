import React from "react";
import { linearTiming, TransitionSeries } from "@remotion/transitions";
import { fade } from "@remotion/transitions/fade";
import { Audio, Sequence, staticFile } from "remotion";
import { Application, Architecture, Intro, Journal, Outro, Security, Telegram, Validation } from "./scenes";

const T = 15;

// Google French voice (gTTS), one clip per scene, starting 0.3 s in.
const Voice: React.FC<{ n: number }> = ({ n }) => (
  <Sequence from={9} name={`Voix ${n}`}>
    <Audio src={staticFile(`vo/vo${n}.mp3`)} />
  </Sequence>
); // 0.5 s cross-fade between scenes

export const DemoVideo: React.FC = () => (
  <TransitionSeries>
    <TransitionSeries.Sequence name="Intro" durationInFrames={270}>
      <Intro />
      <Voice n={1} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Architecture" durationInFrames={285}>
      <Architecture />
      <Voice n={2} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Candidature" durationInFrames={325}>
      <Application />
      <Voice n={3} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Journal" durationInFrames={320}>
      <Journal />
      <Voice n={4} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Validation" durationInFrames={280}>
      <Validation />
      <Voice n={5} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Telegram" durationInFrames={350}>
      <Telegram />
      <Voice n={6} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Securite" durationInFrames={310}>
      <Security />
      <Voice n={7} />
    </TransitionSeries.Sequence>
    <TransitionSeries.Transition presentation={fade()} timing={linearTiming({ durationInFrames: T })} />
    <TransitionSeries.Sequence name="Outro" durationInFrames={265}>
      <Outro />
      <Voice n={8} />
    </TransitionSeries.Sequence>
  </TransitionSeries>
);
