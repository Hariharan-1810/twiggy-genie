import { type Dish, rupees } from "./api";
import type { Answer } from "./mcp";

export type Call = { tool: string; inputs?: Answer | null; answer?: Answer | null };

/** One MCP call: the tool, what the AI sent, and what our server said. A click shows it all. */
export function McpCall({ tool, inputs, answer, isExample }: Call & { isExample?: boolean }) {
  const verdict = answer && (answer.error ? "Refused" : answer.order_placed === false ? "Not yet" : "OK");
  const look = `call ${verdict === "OK" ? "ok" : verdict ? "refused" : ""}`;
  const short = (
    <>
      <code>
        <b>{tool}</b> {Object.entries(inputs ?? {}).map(shorten).join(", ")}
      </code>
      {verdict && <span className="stamp">{verdict}</span>}
      {answer && <p>{summary(answer)}</p>}
    </>
  );
  if (isExample) return <div className={look}>{short}</div>;
  return (
    <details className={look}>
      <summary>{short}</summary>
      <strong className="label">The AI sent</strong>
      <dl>
        {Object.entries(inputs ?? {}).map(([name, value]) => (
          <div key={name}>
            <dt>
              <code>{name}</code>
            </dt>
            <dd>{typeof value === "string" ? value : JSON.stringify(value)}</dd>
          </div>
        ))}
      </dl>
      {!Object.keys(inputs ?? {}).length && <p>Nothing. This tool needs no parameters.</p>}
      <strong className="label">Our server answered</strong>
      {answer ? <pre tabIndex={0}>{JSON.stringify(answer, null, 2)}</pre> : <p>Waiting for the answer…</p>}
    </details>
  );
}

const shorten = ([name, value]: [string, unknown]) => {
  const text = typeof value === "string" ? value : JSON.stringify(value);
  return `${name}: ${text.length > 24 ? `${text.slice(0, 10)}…` : text}`;
};

function summary(answer: Answer): string {
  if (typeof answer.error === "string") return answer.error;
  if (typeof answer.total_restaurants === "number") {
    const found = `${answer.total_restaurants} restaurants match`;
    return answer.hidden_dishes ? `${found}, ${answer.hidden_dishes} unsafe dishes hidden` : found;
  }
  if (Array.isArray(answer.dishes)) return `${answer.dishes.length} dishes`;
  if (answer.order_placed === false) return "A big order needs one more yes";
  if (answer.order_placed) return "Ordered";
  if (typeof answer.status === "string") return answer.status.toLowerCase().replaceAll("_", " ");
  if (typeof answer.total_rupees === "number") {
    const dishes = ((answer.items ?? []) as Dish[]).map((dish) => `${dish.quantity} × ${dish.name}`);
    return [...dishes, rupees(answer.total_rupees)].join(", ");
  }
  return "";
}
