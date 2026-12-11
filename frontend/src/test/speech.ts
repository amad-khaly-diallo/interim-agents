/** Fake Web Speech API (jsdom has none). */
import { vi } from "vitest";

export type SpeechMode = "end" | "error" | "never";

export class FakeUtterance {
  lang = "";
  voice: unknown = null;
  rate = 1;
  volume = 1;
  onend: (() => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  constructor(readonly text: string) {}
}

/** Every non-empty sentence ends (or fails) 10 ms after it starts; "never" = onend never comes. */
export function installSpeech(mode: SpeechMode = "end") {
  const spoken: FakeUtterance[] = [];
  const engine = {
    speak: vi.fn((utterance: FakeUtterance) => {
      if (utterance.text === "") return; // unlock, silent
      spoken.push(utterance);
      if (mode === "never") return;
      setTimeout(() => (mode === "end" ? utterance.onend?.() : utterance.onerror?.({})), 10);
    }),
    cancel: vi.fn(),
    getVoices: () => [
      { lang: "en-US", name: "English" },
      { lang: "fr-FR", name: "Française" },
    ],
  };
  vi.stubGlobal("speechSynthesis", engine);
  vi.stubGlobal("SpeechSynthesisUtterance", FakeUtterance);
  return { engine, spoken };
}
