import { useEffect, useRef, useState } from "react";
import { call } from "./api";
import { type Call, McpCall } from "./McpCall";
import { callTool } from "./mcp";
import { WHAT_IFS, type WhatIf } from "./questions";

/** Questions on one side, and what our server really answers on the other. */
export function WhatIfs() {
  const [open, setOpen] = useState<WhatIf>();
  const [lines, setLines] = useState<(string | Call)[]>([]);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [problem, setProblem] = useState("");
  const console = useRef<HTMLDivElement>(null);

  // Follow the newest line, because the answer that matters comes last.
  useEffect(() => {
    if (!lines.length) return;
    console.current?.scrollTo({ top: console.current.scrollHeight });
    console.current?.scrollIntoView({ block: "nearest" });
  }, [lines, done]);

  /** Make the calls as a fresh test user, and print each one as it happens. */
  async function run(whatIf: WhatIf) {
    setOpen(whatIf);
    setLines([]);
    setDone(false);
    setProblem("");
    setBusy(true);
    try {
      const { token } = await (await call("POST", "/eval/token", whatIf.person)).json();
      await whatIf.run(
        async (tool, inputs) => {
          setLines((before) => [...before, { tool, inputs }]);
          const answer = await callTool(token, tool, inputs);
          setLines((before) => [...before.slice(0, -1), { tool, inputs, answer }]);
          return answer;
        },
        (words) => setLines((before) => [...before, words]),
      );
      setDone(true);
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  }

  return (
    <div className="what-ifs">
      <div>
        {WHAT_IFS.map((one) => (
          <button
            key={one.question}
            aria-pressed={open === one}
            disabled={busy}
            onClick={() => run(one)}
          >
            {one.question}
          </button>
        ))}
      </div>
      <div className="console glass" ref={console} aria-live="polite" tabIndex={0}>
        {!open && <p className="small">Press a question. Its real MCP calls appear here.</p>}
        {open && <p className="small">{open.who}. Real calls to our MCP server, no AI.</p>}
        {lines.map((line, index) =>
          typeof line === "string" ? <p key={index}>{line}</p> : <McpCall key={index} {...line} />,
        )}
        {done && <p className="why">{open?.why}</p>}
        {problem && <p className="problem">{problem}</p>}
      </div>
    </div>
  );
}
