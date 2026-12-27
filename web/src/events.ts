// The chat's logic, apart from the screen: read the live answer and turn it into lines.

import type { Dish } from "./api";

type Data = Record<string, unknown>;

export type ChatEvent =
  | { kind: "words" | "error" | "moved_on"; data: string }
  | { kind: "tool_started"; data: { name: string; inputs: Data } }
  | { kind: "tool_finished"; data: { name: string; answer: Data } }
  | { kind: "done"; data: { latest_turn?: number; backup_model?: string; asks_again?: boolean } };

// For a tool, text is its name.
export type ToolLine = { kind: "tool"; text: string; inputs?: Data | null; answer?: Data | null };
export type Line =
  | { kind: "user" | "error" | "note" | "news"; text: string }
  // asksAgain: only a short question about the preview before it, which still waits for a yes.
  | { kind: "genie"; text: string; asksAgain?: boolean }
  | ToolLine;

/** The events of one answer, as they arrive. A piece may stop anywhere, even inside a letter. */
export async function* readEvents(body: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = body.getReader(); // "for await" is shorter, but older iPhones can't do it here
  const decoder = new TextDecoder();
  let waiting = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) return;
    waiting += decoder.decode(value, { stream: true });
    const events = waiting.split("\n\n");
    waiting = events.pop() ?? ""; // not complete yet
    for (const event of events) {
      const found = /^event: (.+)\ndata: (.+)$/.exec(event);
      if (found) yield { kind: found[1], data: JSON.parse(found[2]!) } as ChatEvent;
    }
  }
}

export function addEvent(lines: Line[], event: ChatEvent): Line[] {
  const last = lines.at(-1);
  switch (event.kind) {
    case "words":
      return last?.kind === "genie"
        ? [...lines.slice(0, -1), { ...last, text: last.text + event.data }]
        : [...lines, { kind: "genie", text: event.data }];
    case "tool_started":
      return [...lines, { kind: "tool", text: event.data.name, inputs: event.data.inputs }];
    case "tool_finished":
      return last?.kind === "tool"
        ? [...lines.slice(0, -1), { ...last, answer: event.data.answer }]
        : lines;
    case "error":
      return [...lines, { kind: "error", text: event.data }];
    case "moved_on": // the page loads the newer chat
      return lines;
    case "done": {
      if (event.data.asks_again && last?.kind === "genie") {
        return [...lines.slice(0, -1), { ...last, asksAgain: true }];
      }
      const name = event.data.backup_model;
      if (!name || lines.some((line) => line.kind === "note")) return lines;
      const text = `Genie's main AI model can't answer right now, so its backup (${name}) does.`;
      return [...lines, { kind: "note", text }];
    }
  }
}

/** The dishes in the latest preview. The question about a big order is about the same ones. */
export function askedAbout(lines: Line[]): Dish[] {
  const preview = lines.findLast((line) => line.kind === "tool" && line.answer?.confirmation_id);
  return ((preview as ToolLine | undefined)?.answer?.items ?? []) as Dish[];
}

/** The preview that waits for the user's yes, if there is one. The server checks this again. */
export function needsYes(lines: Line[]): ToolLine | undefined {
  let askedAgain = false;
  for (const line of lines.toReversed()) {
    if (line.kind === "genie") askedAgain = Boolean(line.asksAgain);
    if (line.kind === "user" && !askedAgain) return undefined;
    if (line.kind !== "tool" || !line.answer) continue;
    if (line.answer.confirmation_id || line.answer.second_confirmation_id) return line;
    if (line.text === "add_to_cart" || line.answer.order_placed) return undefined;
  }
  return undefined;
}
