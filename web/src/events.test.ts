import { describe, expect, test } from "vitest";
import { addEvent, type ChatEvent, type Line, needsYes, readEvents } from "./events";

async function read(...chunks: Uint8Array[]): Promise<ChatEvent[]> {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk);
      controller.close();
    },
  });
  const events = [];
  for await (const event of readEvents(body)) events.push(event);
  return events;
}

const bytes = (text: string) => new TextEncoder().encode(text);

function linesAfter(...events: ChatEvent[]): Line[] {
  return events.reduce(addEvent, [{ kind: "user", text: "a dosa" }] as Line[]);
}

describe("reading the live answer", () => {
  test("several events in one piece", async () => {
    const text = 'event: words\ndata: "Hi"\n\nevent: done\ndata: {}\n\n';
    expect(await read(bytes(text))).toEqual([
      { kind: "words", data: "Hi" },
      { kind: "done", data: {} },
    ]);
  });

  test("one event cut anywhere, even inside the ₹ sign", async () => {
    const all = bytes('event: words\ndata: "₹100"\n\n');
    for (let cut = 1; cut < all.length; cut++) {
      expect(await read(all.slice(0, cut), all.slice(cut))).toEqual([
        { kind: "words", data: "₹100" },
      ]);
    }
  });

  test("the server's keep-alive pings are skipped", async () => {
    expect(await read(bytes(': ping\n\nevent: words\ndata: "Hi"\n\n: ping\n\n'))).toHaveLength(1);
  });

  test("an event cut off by a lost connection is left out", async () => {
    expect(await read(bytes('event: words\ndata: "Hi'))).toEqual([]);
  });
});

describe("the lines of the chat", () => {
  const started: ChatEvent = { kind: "tool_started", data: { name: "view_cart", inputs: {} } };
  const finished: ChatEvent = {
    kind: "tool_finished",
    data: { name: "view_cart", answer: { total_rupees: 100 } },
  };

  test("words that follow each other make one line", () => {
    const lines = linesAfter({ kind: "words", data: "Hel" }, { kind: "words", data: "lo" });
    expect(lines.slice(1)).toEqual([{ kind: "genie", text: "Hello" }]);
  });

  test("a tool shows while it runs, then gets its answer", () => {
    expect(linesAfter(started).at(-1)).toEqual({ kind: "tool", text: "view_cart", inputs: {} });
    expect(linesAfter(started, finished).at(-1)).toEqual({
      kind: "tool",
      text: "view_cart",
      inputs: {},
      answer: { total_rupees: 100 },
    });
  });

  test("words after a tool start a new line", () => {
    const lines = linesAfter({ kind: "words", data: "Wait" }, started, finished, {
      kind: "words",
      data: "Done",
    });
    expect(lines.map((line) => line.kind)).toEqual(["user", "genie", "tool", "genie"]);
  });

  test("an error is a line of its own", () => {
    expect(linesAfter({ kind: "error", data: "Come back later." }).at(-1)).toEqual({
      kind: "error",
      text: "Come back later.",
    });
  });
});

describe("when the Yes button shows", () => {
  const tool = (text: string, answer: Record<string, unknown>): Line => ({
    kind: "tool",
    text,
    inputs: {},
    answer,
  });
  const user: Line = { kind: "user", text: "order it" };
  const genie: Line = { kind: "genie", text: "Shall I place this order?" };
  const preview = tool("preview_order", { confirmation_id: "a" });

  test("under the latest preview", () => {
    expect(needsYes([user, preview, genie])).toBe(preview);
    const newer = tool("preview_order", { confirmation_id: "b" });
    expect(needsYes([user, preview, newer, genie])).toBe(newer);
  });

  test("again when the shop asks a second time", () => {
    const second = tool("place_order", { order_placed: false, second_confirmation_id: "b" });
    expect(needsYes([user, preview, genie, { kind: "user", text: "yes" }, second, genie])).toBe(
      second,
    );
  });

  test("not once the user has replied, or the order is placed", () => {
    expect(needsYes([user, preview, genie, { kind: "user", text: "wait" }])).toBeUndefined();
    const placed = tool("place_order", { order_placed: true });
    expect(needsYes([user, preview, placed])).toBeUndefined();
  });

  test("still, after a yes over Genie's voice and a short question", () => {
    const over: Line = { kind: "user", text: "… yes" };
    const events: ChatEvent[] = [
      { kind: "words", data: "Shall I order it?" },
      { kind: "done", data: { latest_turn: 4, asks_again: true } },
    ];
    const lines = events.reduce(addEvent, [user, preview, genie, over]);
    expect(lines.at(-1)).toEqual({ kind: "genie", text: "Shall I order it?", asksAgain: true });
    expect(needsYes(lines)).toBe(preview);
    expect(needsYes([...events.reduce(addEvent, [...lines, over])])).toBe(preview);
    expect(needsYes([...lines, { kind: "user", text: "wait" }])).toBeUndefined();
    expect(needsYes([user, preview, genie, over, { kind: "genie", text: "Hm?" }])).toBeUndefined();
  });

  test("not when the cart changed after the preview", () => {
    const changed = tool("add_to_cart", { total_rupees: 200 });
    expect(needsYes([user, preview, changed])).toBeUndefined();
  });

  test("not when the preview was refused", () => {
    expect(needsYes([user, tool("preview_order", { error: "The cart is empty." })])).toBeUndefined();
  });
});

describe("more edges", () => {
  const tool = (text: string, answer?: Record<string, unknown>): Line => ({
    kind: "tool",
    text,
    answer,
  });
  const preview = tool("preview_order", { confirmation_id: "a" });

  test("an empty answer gives no events", async () => {
    expect(await read()).toEqual([]);
    expect(await read(bytes(""))).toEqual([]);
  });

  test("an answer to a tool that was never started changes nothing", () => {
    const finished: ChatEvent = {
      kind: "tool_finished",
      data: { name: "view_cart", answer: {} },
    };
    expect(linesAfter(finished)).toEqual(linesAfter());
  });

  test("done adds no line", () => {
    expect(linesAfter({ kind: "done", data: {} })).toEqual(linesAfter());
  });

  test("no Yes button in an empty chat, or in one loaded again", () => {
    expect(needsYes([])).toBeUndefined();
    expect(needsYes([tool("preview_order")])).toBeUndefined();
  });

  test("the Yes button stays after looking, or after an order that was refused", () => {
    expect(needsYes([preview, tool("view_cart", { total_rupees: 100 })])).toBe(preview);
    expect(needsYes([preview, tool("place_order", { error: "Not ordered." })])).toBe(preview);
  });
});

test("the first answer from the backup model adds one note, and no more", () => {
  const byBackup: ChatEvent = { kind: "done", data: { latest_turn: 8, backup_model: "gemini-x" } };
  const lines = linesAfter({ kind: "words", data: "Hi" }, byBackup, byBackup);

  expect(lines.filter((line) => line.kind === "note")).toHaveLength(1);
  expect(lines.at(-1)?.text).toContain("gemini-x");
  expect(linesAfter({ kind: "done", data: { latest_turn: 8 } })).toHaveLength(1);
});
