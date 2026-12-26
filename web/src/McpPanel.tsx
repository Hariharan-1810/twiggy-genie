import type { ToolLine } from "./events";
import { McpCall } from "./McpCall";

/** Every MCP call of this chat, newest first. */
export function McpPanel({ calls }: { calls: ToolLine[] }) {
  return (
    <section className="mcp-panel panel glass" aria-label="MCP calls">
      <header>
        <h2>MCP calls</h2>
        <span className="small">{calls.length ? `${calls.length} in this chat` : "Live"}</span>
      </header>
      <div className="scroll">
        {!calls.length && (
          <p className="empty">Ask Genie something. Every tool it uses on our server shows up here.</p>
        )}
        {calls.toReversed().map((line, index) => (
          <McpCall
            key={calls.length - index}
            tool={line.text}
            inputs={line.inputs}
            answer={line.answer}
          />
        ))}
      </div>
    </section>
  );
}
