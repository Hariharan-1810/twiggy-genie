// Speaking to Genie, and Genie speaking back. Both are built into the browser, so no sound ever
// reaches our server. The browser may send it to its maker, like Google, to find the words.

const LANGUAGE = "en-IN"; // Indian English

/** The part of the browser's speech service that we use. TypeScript doesn't know it yet. */
type Recognition = {
  lang: string;
  interimResults: boolean;
  start: () => void;
  abort: () => void;
  onresult: (event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void;
  onerror: (event: { error: string }) => void;
  onend: () => void;
};
type Maker = new () => Recognition;

const maker = (): Maker | undefined => {
  const browser = globalThis as { SpeechRecognition?: Maker; webkitSpeechRecognition?: Maker };
  return browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
};

export const canListen = () => maker() !== undefined;

export const NOTHING_HEARD = "I didn’t hear anything. Press the microphone and try again.";
const PROBLEMS: Record<string, string> = {
  "no-speech": NOTHING_HEARD,
  "not-allowed": "Your browser blocks the microphone. Allow it for this page, or type instead.",
  "audio-capture": "No microphone was found. Please type instead.",
};

type Handlers = {
  onWords: (words: string) => void; // what was heard so far
  onDone: (words: string, problem: string) => void; // once, with either words or a problem
};

/** Listen until the person stops speaking. To drop it means: forget what was heard. */
export function listen({ onWords, onDone }: Handlers): { drop: () => void } {
  const ears = new (maker()!)();
  let words = "";
  let problem = "";
  let isDropped = false;
  ears.lang = LANGUAGE;
  ears.interimResults = true;
  ears.onresult = ({ results }) => {
    if (isDropped) return;
    words = Array.from(results, (result) => result[0]!.transcript).join("");
    onWords(words);
  };
  ears.onerror = ({ error }) => {
    problem = PROBLEMS[error] ?? "Speaking doesn’t work right now. Please type instead.";
  };
  ears.onend = () => {
    if (isDropped) return;
    if (!problem && !words.trim()) problem = NOTHING_HEARD;
    onDone(problem ? "" : words.trim(), problem);
  };
  ears.start();
  return {
    drop() {
      isDropped = true;
      ears.abort();
    },
  };
}

/** Genie's text the way a person would read it: no stars, and "1090 rupees". */
export function speakable(text: string): string {
  return text
    .replaceAll("**", "")
    .replace(/^\s*[*-] /gm, "")
    .replace(/₹\s?([\d,]+)/g, (_, amount: string) => `${amount.replaceAll(",", "")} rupees`)
    .replace(/([.!?:,]?)\s*\n+\s*/g, (_, mark: string) => `${mark || "."} `)
    .trim();
}

/** Say this aloud, instead of anything that is still being said. */
export function say(text: string, onEnd: () => void) {
  const speech = new SpeechSynthesisUtterance(speakable(text));
  speech.lang = /[\u0900-\u097F]/.test(text) ? "hi-IN" : LANGUAGE; // Hindi letters
  const voice = speechSynthesis
    .getVoices()
    .find((one) => one.lang.replace("_", "-") === speech.lang);
  if (voice) speech.voice = voice;
  // Some browsers forget to say that a long text has ended. Then the clock does, well after it.
  const timer = setTimeout(onEnd, 4000 + text.length * 110);
  speech.onend = speech.onerror = () => {
    clearTimeout(timer);
    onEnd();
  };
  speechSynthesis.cancel();
  speechSynthesis.speak(speech);
}

export const beQuiet = () => globalThis.speechSynthesis?.cancel();
