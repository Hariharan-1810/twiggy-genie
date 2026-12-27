import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { Conversation, notEcho, TIME_TO_THINK } from "./conversation";
import { NOTHING_HEARD } from "./voice";

const ASK = "1 Masala Dosa for 272 rupees. Shall I place this order?";

/** A pretend microphone and speaker. The test says what is heard and when Genie is done. */
type Ears = { onWords: (w: string) => void; onDone: (w: string, p: string) => void };
let ears: Ears | undefined;
let finishSpeaking: () => void;
const drop = vi.fn();
const say = vi.fn((_text: string, onEnd: () => void) => {
  finishSpeaking = onEnd;
});
const beQuiet = vi.fn();
const on = { state: vi.fn(), words: vi.fn(), spoken: vi.fn(), problem: vi.fn() };

function start() {
  const listen = (handlers: Ears) => {
    ears = handlers;
    return { drop: () => (drop(), (ears = undefined)) };
  };
  const talk = new Conversation({ listen, say, beQuiet }, on);
  talk.start();
  return talk;
}
const state = () => on.state.mock.lastCall?.[0];
/** The microphone ends its turn by itself after a short pause. */
function pauseAfter(words: string, problem = "") {
  const now = ears!;
  ears = undefined;
  now.onDone(words, problem);
}
/** Say this, and then nothing more. */
function hear(words: string, problem = "") {
  pauseAfter(words, problem);
  if (words) vi.advanceTimersByTime(TIME_TO_THINK);
}

afterEach(() => vi.useRealTimers());
beforeEach(() => {
  vi.useFakeTimers();
  vi.clearAllMocks();
  ears = undefined;
});

test("one press is enough: listen, answer aloud, and listen again", () => {
  const talk = start();
  expect(state()).toBe("listening");

  hear("a masala dosa");
  expect(on.spoken).toHaveBeenLastCalledWith("a masala dosa");
  expect([state(), ears]).toEqual(["thinking", undefined]);

  talk.answer(ASK);
  expect(say).toHaveBeenCalledWith(ASK, expect.any(Function));
  expect(state()).toBe("speaking");
  finishSpeaking();
  expect(state()).toBe("listening");

  hear("yes");
  expect(on.spoken).toHaveBeenLastCalledWith("yes");
});

test("it waits while you think, and joins what you say next", () => {
  start();
  pauseAfter("yes");
  vi.advanceTimersByTime(TIME_TO_THINK - 1);
  expect([on.spoken.mock.calls.length, state()]).toEqual([0, "listening"]);

  ears!.onWords("but make");
  expect(on.words).toHaveBeenLastCalledWith("yes but make");
  vi.advanceTimersByTime(TIME_TO_THINK * 3); // still talking, so no hurry
  expect(on.spoken).not.toHaveBeenCalled();

  hear("but make it two");
  expect(on.spoken.mock.calls).toEqual([["yes but make it two"]]);
});

test("a yes is not sent when the words after it were lost", () => {
  start();
  pauseAfter("yes");
  ears!.onWords("but make");
  pauseAfter("", "Speaking doesn’t work right now.");
  vi.advanceTimersByTime(TIME_TO_THINK * 2);
  expect(on.spoken).not.toHaveBeenCalled();
  expect(state()).toBe("off");

  start();
  pauseAfter("yes");
  ears!.onWords("but make");
  pauseAfter("", NOTHING_HEARD);
  for (let i = 0; i < 3 && ears; i++) pauseAfter("", NOTHING_HEARD);
  expect(on.spoken).not.toHaveBeenCalled();
});

test("words that come all at once at the end of a turn stop Genie too", () => {
  start().answer(ASK);
  pauseAfter("no make it two");
  expect(beQuiet).toHaveBeenCalledOnce();
  finishSpeaking(); // the browser says so when it is stopped
  vi.advanceTimersByTime(TIME_TO_THINK);
  expect(on.spoken.mock.calls).toEqual([["… no make it two"]]);
});

test("what was said over Genie's voice stays marked after a pause", () => {
  start().answer(ASK);
  ears!.onWords("stop");
  pauseAfter("stop");
  hear("yes");
  expect(on.spoken.mock.calls).toEqual([["… stop yes"]]);
});

test("typing, a button or the stop button forgets the words that were waiting", () => {
  const talk = start();
  pauseAfter("yes");
  talk.wait();
  vi.advanceTimersByTime(TIME_TO_THINK * 2);
  talk.answer("");
  pauseAfter("yes");
  talk.stop();
  vi.advanceTimersByTime(TIME_TO_THINK * 2);
  expect(on.spoken).not.toHaveBeenCalled();
});

test("talking stops Genie at once, and only your words are sent", () => {
  start().answer(ASK);

  ears!.onWords("masala dosa for");
  expect(beQuiet).not.toHaveBeenCalled();

  ears!.onWords("masala dosa for no make it two");
  expect(beQuiet).toHaveBeenCalledOnce();
  expect(state()).toBe("listening");
  expect(on.words).toHaveBeenLastCalledWith("no make it two");

  hear("masala dosa for no make it two");
  expect(on.spoken.mock.calls).toEqual([["… no make it two"]]);
});

test.each(["not ok", "ok", "is it ok", "yes"])(
  "%j over Genie's voice interrupts, but is marked, so that it can't order",
  (heard) => {
    // Its "not" is also Genie's word. Without the mark, "not ok" would become a plain "ok".
    start().answer("It is not spicy. Shall I place this order?");
    ears!.onWords(heard);
    expect(beQuiet).toHaveBeenCalledOnce();
    hear(heard);
    expect(on.spoken.mock.lastCall![0]).toMatch(/^… /);
  },
);

test("the same words after Genie has finished are not marked", () => {
  start().answer("It is not spicy. Shall I place this order?");
  finishSpeaking();
  hear("not ok");
  expect(on.spoken).toHaveBeenLastCalledWith("not ok");
});

test("Genie's own voice is never sent, not even when it says yes", () => {
  start().answer("Please say yes to place this order.");
  ears!.onWords("say yes to");
  hear("say yes to place this order");

  expect(on.spoken).not.toHaveBeenCalled();
  expect(beQuiet).not.toHaveBeenCalled();
  expect(ears, "it goes on listening").toBeDefined();
});

test("what the microphone still has of Genie's voice is thrown away at the end", () => {
  start().answer(ASK);
  const old = ears!;
  drop.mockClear();
  finishSpeaking();
  expect(drop).toHaveBeenCalledOnce();
  expect(ears).not.toBe(old);
});

test("Genie's last words, heard just after it has finished, are not yours", () => {
  // "place the order" is also a yes, so this would order something.
  start().answer("1 Dosa for 100 rupees. Shall I place the order?");
  finishSpeaking();
  vi.advanceTimersByTime(300);
  ears!.onWords("place the order");
  hear("place the order");
  expect(on.spoken).not.toHaveBeenCalled();
  expect(state()).toBe("listening");
});

test("a quick answer of your own counts, and so do Genie's words a moment later", () => {
  const talk = start();
  talk.answer("Shall I place the order?");
  finishSpeaking();
  ears!.onWords("yes");
  hear("yes");
  expect(on.spoken).toHaveBeenLastCalledWith("yes");

  talk.answer("Shall I place the order?");
  finishSpeaking();
  vi.advanceTimersByTime(3000);
  ears!.onWords("place the order");
  hear("place the order");
  expect(on.spoken).toHaveBeenLastCalledWith("place the order");
});

test("a long silence ends it, but silence while Genie speaks doesn't count", () => {
  const talk = start();
  talk.answer(ASK);
  for (let i = 0; i < 5; i++) hear("", NOTHING_HEARD);
  expect(state()).toBe("speaking");

  finishSpeaking();
  hear("", NOTHING_HEARD);
  hear("", NOTHING_HEARD);
  expect(state()).toBe("listening");
  hear("", NOTHING_HEARD);
  expect(state()).toBe("off");
  expect(on.problem.mock.lastCall![0]).toContain("quiet");
});

test("a blocked microphone ends it with the reason", () => {
  start();
  hear("", "Your browser blocks the microphone.");
  expect([state(), on.problem.mock.lastCall![0]]).toEqual([
    "off",
    "Your browser blocks the microphone.",
  ]);
});

test("a microphone that fails while Genie speaks is tried again afterwards", () => {
  // Some phones can't listen and speak at the same time.
  start().answer(ASK);
  hear("", "Speaking doesn’t work right now.");
  expect([state(), ears]).toEqual(["speaking", undefined]);
  finishSpeaking();
  expect([state(), ears === undefined]).toEqual(["listening", false]);
});

test("a button in the chat makes it wait, and an empty answer lets it go on", () => {
  const talk = start();
  talk.wait();
  expect([state(), ears]).toEqual(["thinking", undefined]);
  talk.answer("");
  expect([state(), say.mock.calls.length]).toEqual(["listening", 0]);
});

test("stopping a conversation that isn't on leaves a typed message alone", () => {
  const talk = start();
  talk.stop();
  vi.clearAllMocks();
  talk.stop(); // going to another page does this
  expect([on.words, on.state, beQuiet].map((one) => one.mock.calls.length)).toEqual([0, 0, 0]);
});

test("stopping is final, whatever still arrives", () => {
  const talk = start();
  talk.answer(ASK);
  talk.stop();
  expect(state()).toBe("off");
  finishSpeaking();
  talk.answer("Too late.");
  talk.wait();
  expect([state(), ears, say.mock.calls.length]).toEqual(["off", undefined, 1]);
});

test.each([
  ["masala dosa for 272", ""],
  ["Shall I place", ""],
  ["yes", "yes"], // one clear word is enough to interrupt
  ["place this order yes please", "yes please"],
  ["masala dhosa", ""], // Genie misheard, not a person
  ["stop", "stop"],
  ["haan kar do", "haan kar do"],
  ["add two idlis for me", "add two idlis for me"],
  ["masala dosa actually", ""], // one unclear word isn't enough yet
  ["masala dosa actually make", "actually make"],
  ["place this", ""], // but not when it is Genie's own word
  ["dosa for 1090 rupees shall", ""], // the way "₹1,090" sounds
  ["", ""],
])("while Genie says the question, %j means the person said %j", (heard, person) => {
  expect(notEcho(heard, `${ASK} That makes ₹1,090.`)).toBe(person);
});
