// The chat's logic, apart from the screen: read the live answer and turn it into lines.

type Data = Record<string, unknown>;

export type ChatEvent =
  | { kind: "words" | "error" | "moved_on"; data: string }
  | { kind: "tool_started"; data: { name: string; inputs: Data } }
  | { kind: "tool_finished"; data: { name: string; answer: Data } }
  | { kind: "done"; data: { latest_turn?: number; backup_model?: string } };

// For a tool, text is its name. A chat loaded again has no inputs or answers.
export type ToolLine = { kind: "tool"; text: string; inputs?: Data; answer?: Data };
export type Line = { kind: "user" | "genie" | "error" | "note"; text: string } | ToolLine;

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
      const name = event.data.backup_model;
      if (!name || lines.some((line) => line.kind === "note")) return lines;
      const text = `Genie's main AI model has used up its free answers for today, so its backup (${name}) is answering now.`;
      return [...lines, { kind: "note", text }];
    }
  }
}

/** The preview that waits for the user's yes, if there is one. The server checks this again. */
export function needsYes(lines: Line[]): ToolLine | undefined {
  for (const line of lines.toReversed()) {
    if (line.kind === "user") return undefined;
    if (line.kind !== "tool" || !line.answer) continue;
    if (line.answer.confirmation_id || line.answer.second_confirmation_id) return line;
    if (line.text === "add_to_cart" || line.answer.order_placed) return undefined;
  }
  return undefined;
}
