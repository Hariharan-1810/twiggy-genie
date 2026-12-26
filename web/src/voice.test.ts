import { afterEach, expect, test, vi } from "vitest";
import { canListen, listen, say, speakable } from "./voice";

afterEach(() => vi.unstubAllGlobals());

/** Stands in for the browser's speech service. The test says what it hears. */
class Ears {
  static now: Ears;
  lang = "";
  interimResults = false;
  onresult?: (event: unknown) => void;
  onerror?: (event: unknown) => void;
  onend?: () => void;
  start = vi.fn();
  abort = vi.fn();
  constructor() {
    Ears.now = this;
  }
  hears(...pieces: string[]) {
    this.onresult?.({ results: pieces.map((transcript) => [{ transcript }]) });
  }
}

function start() {
  vi.stubGlobal("webkitSpeechRecognition", Ears);
  const onWords = vi.fn();
  const onDone = vi.fn();
  const { drop } = listen({ onWords, onDone });
  return { onWords, onDone, drop, ears: Ears.now };
}

test("words appear while you speak, and are handed over once when you stop", () => {
  const { onWords, onDone, ears } = start();
  expect([ears.lang, ears.interimResults]).toEqual(["en-IN", true]);

  ears.hears("two masala");
  ears.hears("two masala dosas", " please");
  expect(onWords.mock.calls).toEqual([["two masala"], ["two masala dosas please"]]);
  expect(onDone).not.toHaveBeenCalled();

  ears.onend?.();
  expect(onDone.mock.calls).toEqual([["two masala dosas please", ""]]);
});

test.each([
  ["not-allowed", "microphone"],
  ["no-speech", "didn’t hear"],
  ["network", "Please type"],
])("%s is explained, and nothing half-heard is sent", (error, words) => {
  const { onDone, ears } = start();
  ears.hears("cancel my");
  ears.onerror?.({ error });
  ears.onend?.();
  expect(onDone).toHaveBeenCalledTimes(1);
  expect(onDone.mock.calls[0]![0]).toBe("");
  expect(onDone.mock.calls[0]![1]).toContain(words);
});

test("silence without an error is explained too", () => {
  const { onDone, ears } = start();
  ears.onend?.();
  expect(onDone.mock.calls[0]).toEqual(["", expect.stringContaining("didn’t hear")]);
});

test("what is dropped is forgotten, whatever still arrives", () => {
  const { onWords, onDone, drop, ears } = start();
  drop();
  expect(ears.abort).toHaveBeenCalledOnce();
  ears.hears("late words");
  ears.onerror?.({ error: "aborted" });
  ears.onend?.();
  expect([onWords, onDone].map((one) => one.mock.calls.length)).toEqual([0, 0]);
});

test("a browser without speech has no microphone", () => {
  expect(canListen()).toBe(false);
  vi.stubGlobal("webkitSpeechRecognition", Ears);
  expect(canListen()).toBe(true);
});

test("an answer is made ready for speaking", () => {
  expect(speakable("1 **Dosa**, ₹1,090.\n* Idli: ₹60\n\nShall I place it?")).toBe(
    "1 Dosa, 1090 rupees. Idli: 60 rupees. Shall I place it?",
  );
});

test("a browser that forgets to say it has finished doesn't block the conversation", () => {
  vi.useFakeTimers();
  vi.stubGlobal("SpeechSynthesisUtterance", class {});
  vi.stubGlobal("speechSynthesis", { speak: vi.fn(), cancel: vi.fn(), getVoices: () => [] });
  const onEnd = vi.fn();
  say("Shall I place this order?", onEnd);
  vi.advanceTimersByTime(3000);
  expect(onEnd).not.toHaveBeenCalled();
  vi.advanceTimersByTime(10_000);
  expect(onEnd).toHaveBeenCalledOnce();
  vi.useRealTimers();
});

test("Genie speaks with an Indian English voice, and one answer at a time", () => {
  class Utterance {
    lang = "";
    voice?: unknown;
    onend?: () => void;
    onerror?: () => void;
    constructor(readonly text: string) {}
  }
  const speak = vi.fn();
  const cancel = vi.fn();
  const indian = { lang: "en_IN" }; // some phones write it like this
  vi.stubGlobal("SpeechSynthesisUtterance", Utterance);
  vi.stubGlobal("speechSynthesis", { speak, cancel, getVoices: () => [{ lang: "en-US" }, indian] });
  const onEnd = vi.fn();

  say("**Hi**", onEnd);

  expect(cancel).toHaveBeenCalledBefore(speak);
  expect(speak.mock.calls[0]![0]).toMatchObject({ text: "Hi", lang: "en-IN", voice: indian });
  say("आपका ऑर्डर हो गया", onEnd);
  expect(speak.mock.calls[1]![0]).toMatchObject({ lang: "hi-IN" });
  speak.mock.calls[0]![0].onend();
  expect(onEnd).toHaveBeenCalledOnce();
});
