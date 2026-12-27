// A spoken conversation: listen, answer aloud, listen again, until the person ends it. The
// microphone stays open while Genie speaks, so a person can interrupt.

import { NOTHING_HEARD, speakable } from "./voice";

export type State = "off" | "listening" | "thinking" | "speaking";

type Hearing = {
  onWords: (words: string) => void;
  onDone: (words: string, problem: string) => void;
};
type Browser = {
  listen: (handlers: Hearing) => { drop: () => void };
  say: (text: string, onEnd: () => void) => void;
  beQuiet: () => void;
};
type Reports = {
  state: (state: State) => void;
  words: (words: string) => void; // shown while the person speaks
  spoken: (words: string) => void; // for Genie
  problem: (problem: string) => void;
};

export const TIME_TO_THINK = 1800; // milliseconds of silence before your words are sent
const TAIL_LASTS = 1200; // milliseconds
const MOST_SILENCES = 3; // the browser gives up after about 8 seconds each time

export class Conversation {
  #isOn = false;
  #ears?: { drop: () => void };
  #saying = ""; // what Genie is saying right now
  #echo = ""; // what this turn of the microphone may have heard of Genie
  #silences = 0;
  #tail = ""; // what Genie has just finished saying
  #tailUntil = 0;
  #held = ""; // your words so far, while you may be thinking
  #isOverGenie = false; // some of them were said while Genie was speaking
  #isTalking = false; // new words are coming in, but this turn isn't over
  #timer?: ReturnType<typeof setTimeout>;

  constructor(
    private readonly browser: Browser,
    private readonly report: Reports,
  ) {}

  start() {
    this.#isOn = true;
    this.#silences = 0;
    this.#listen();
  }

  stop() {
    if (!this.#isOn) return; // or it would clear a message that is being typed
    this.#isOn = false;
    this.#saying = "";
    this.#closeEars();
    this.browser.beQuiet();
    this.report.words("");
    this.report.state("off");
  }

  /** Genie is working on something, so nothing can be sent now. */
  wait() {
    if (!this.#isOn) return;
    this.#saying = "";
    this.#closeEars();
    this.browser.beQuiet();
    this.report.state("thinking");
  }

  /** Say Genie's answer, and listen meanwhile. */
  answer(text: string) {
    if (!this.#isOn) return;
    this.#closeEars();
    this.#silences = 0;
    this.#saying = text;
    if (text) this.browser.say(text, () => this.#spoken(text));
    this.#listen();
  }

  #spoken(text: string) {
    if (!this.#isOn || this.#saying !== text) return; // stopped or interrupted
    this.#saying = "";
    this.#closeEars(); // it may still hold some of Genie's last words
    this.#tail = text;
    this.#tailUntil = Date.now() + TAIL_LASTS;
    this.#listen();
  }

  #listen() {
    this.#echo = this.#saying;
    this.#isTalking = false;
    this.report.state(this.#saying ? "speaking" : "listening");
    this.#ears = this.browser.listen({
      onWords: (heard) => this.#hear(heard),
      onDone: (heard, problem) => this.#turnOver(heard, problem),
    });
  }

  #hear(heard: string) {
    // The speaker can be a little behind. Only Genie's words, right after Genie: still Genie.
    if (this.#tail && Date.now() < this.#tailUntil && !notEcho(heard, this.#tail)) {
      this.#echo = this.#tail;
    }
    this.#tail = "";
    const words = notEcho(heard, this.#echo);
    if (!words) return;
    this.#interrupt();
    this.#isTalking = true;
    clearTimeout(this.#timer);
    this.report.words(this.#with(words));
  }

  #interrupt() {
    if (!this.#saying) return;
    this.#saying = "";
    this.browser.beQuiet();
    this.report.state("listening");
  }

  #with(words: string) {
    return [this.#held, words].filter(Boolean).join(" ");
  }

  /** The person was quiet long enough. */
  #send() {
    // Said over Genie's voice: a word may be missing, like the "not" in "not ok", and they may
    // not have heard the whole question. The dots show it, and our server never takes a
    // message with them as a yes. Genie then asks again.
    const words = this.#isOverGenie ? `… ${this.#held}` : this.#held;
    this.wait();
    this.report.words("");
    this.report.spoken(words);
  }

  #turnOver(heard: string, problem: string) {
    this.#ears = undefined;
    const words = notEcho(heard, this.#echo);
    if (words) {
      // The person said something. Keep it, and wait whether more is coming.
      this.#interrupt();
      this.#held = this.#with(words);
      this.#isOverGenie ||= Boolean(this.#echo);
      this.#silences = 0;
      this.report.words(this.#held);
      this.#timer = setTimeout(() => this.#send(), TIME_TO_THINK);
      this.#listen();
    } else if (this.#held) {
      // Nothing more came, so the message is complete.
      // Words that were lost may have changed the meaning: "yes" and then "but make it two".
      if (this.#isTalking) this.#end(problem);
      else this.#send();
    } else if (problem && problem !== NOTHING_HEARD) {
      // A real problem, like a blocked microphone.
      if (this.#saying) return; // some phones can't do both. #spoken listens again
      this.#end(problem);
    } else if (this.#saying || ++this.#silences < MOST_SILENCES) this.#listen();
    else this.#end("It was quiet for a while, so I stopped listening.");
  }

  #end(problem: string) {
    this.stop();
    this.report.problem(problem);
  }

  /** Also forgets the words that were waiting. */
  #closeEars() {
    this.#ears?.drop();
    this.#ears = undefined;
    clearTimeout(this.#timer);
    this.#held = "";
    this.#isOverGenie = false;
  }
}

// One of these is enough to interrupt Genie. Otherwise it takes two new words, because the
// microphone sometimes mishears one word of Genie's own voice.
const CLEAR = "yes yeah no stop wait ok okay cancel haan nahi ruko हाँ हां नहीं रुको".split(" ");

const wordsIn = (text: string) => text.toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) ?? [];

/** The person's part of what was heard while Genie was saying `echo`, or nothing. Genie says
 * "Shall I place this order?" and the microphone hears "place this order no make it two": then the
 * person said "no make it two". */
export function notEcho(heard: string, echo: string): string {
  if (!echo) return heard;
  const genies = new Set(wordsIn(`${echo} ${speakable(echo)}`));
  const words = heard.split(/\s+/).filter(Boolean);
  const isNew = words.map((word) => wordsIn(word).some((one) => !genies.has(one)));
  const isClear = words.map((word) => wordsIn(word).some((one) => CLEAR.includes(one)));
  const first = words.findIndex(
    (_, at) => isNew[at] && (isClear[at] || isNew[at + 1] || isNew[at + 2]),
  );
  return first < 0 ? "" : words.slice(first).join(" ");
}
