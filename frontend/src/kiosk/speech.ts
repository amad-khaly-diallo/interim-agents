/**
 * Web Speech API (`speechSynthesis`), French voice if the browser has one. Browsers only speak
 * after a user gesture: `unlockSpeech()` is called from the "Démarrer la borne" button.
 */
export type SpeechOutcome = "spoken" | "failed" | "unsupported";

const LANG = "fr-FR";

function synthesis(): SpeechSynthesis | null {
  return typeof window !== "undefined" && "speechSynthesis" in window
    ? window.speechSynthesis
    : null;
}

export const speechSupported = () =>
  synthesis() !== null && typeof SpeechSynthesisUtterance !== "undefined";

/** onend never comes on some browsers: give up waiting after the expected duration + margin. */
export function speechTimeoutMs(text: string): number {
  return 8_000 + text.length * 120;
}

function frenchVoice(engine: SpeechSynthesis): SpeechSynthesisVoice | null {
  const voices = engine.getVoices();
  return (
    voices.find((voice) => voice.lang === LANG) ??
    voices.find((voice) => voice.lang.toLowerCase().startsWith("fr")) ??
    null
  );
}

/** Called within the click that starts the kiosk: an empty utterance unlocks speech. */
export function unlockSpeech(): void {
  const engine = synthesis();
  if (engine === null || !speechSupported()) return;
  try {
    const utterance = new SpeechSynthesisUtterance("");
    utterance.lang = LANG;
    utterance.volume = 0;
    engine.speak(utterance);
  } catch {
    // Not fatal: the first real sentence will try again.
  }
}

export function cancelSpeech(): void {
  synthesis()?.cancel();
}

/** Resolves once: end of speech, error, or the safety delay (counted as spoken). */
export function speak(text: string): Promise<SpeechOutcome> {
  const engine = synthesis();
  if (engine === null || !speechSupported()) return Promise.resolve("unsupported");
  return new Promise((resolve) => {
    let settled = false;
    const finish = (outcome: SpeechOutcome) => {
      if (settled) return;
      settled = true;
      clearTimeout(safety);
      resolve(outcome);
    };
    const safety = setTimeout(() => finish("spoken"), speechTimeoutMs(text));
    try {
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = LANG;
      const voice = frenchVoice(engine);
      if (voice !== null) utterance.voice = voice;
      utterance.rate = 0.95;
      utterance.onend = () => finish("spoken");
      utterance.onerror = () => finish("failed");
      engine.cancel(); // nothing left over from a previous sentence
      engine.speak(utterance);
    } catch {
      finish("failed");
    }
  });
}
