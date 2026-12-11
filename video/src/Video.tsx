import React from "react";
import { Series } from "remotion";
import { Application, Architecture, Hook, Journal, Outro, Security, Telegram, Validation } from "./reel";

// Each scene opens with an iris reveal and closes with a blur-out: plain cuts are enough here.
export const DemoVideo: React.FC = () => (
  <Series>
    <Series.Sequence name="Accroche" durationInFrames={150}><Hook /></Series.Sequence>
    <Series.Sequence name="Architecture" durationInFrames={220}><Architecture /></Series.Sequence>
    <Series.Sequence name="Candidature" durationInFrames={330}><Application /></Series.Sequence>
    <Series.Sequence name="Journal" durationInFrames={230}><Journal /></Series.Sequence>
    <Series.Sequence name="Validation" durationInFrames={300}><Validation /></Series.Sequence>
    <Series.Sequence name="Telegram" durationInFrames={300}><Telegram /></Series.Sequence>
    <Series.Sequence name="Securite" durationInFrames={280}><Security /></Series.Sequence>
    <Series.Sequence name="Fin" durationInFrames={260}><Outro /></Series.Sequence>
  </Series>
);
