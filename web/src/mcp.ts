// Real calls to our own MCP server, the same ones that Claude sends.

export type Answer = Record<string, unknown>;

/** Use one tool. A refusal is an answer too: { error: "why" }. */
export async function callTool(key: string, tool: string, inputs: Answer): Promise<Answer> {
  const request = fetch("/mcp", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${key}`,
      "Content-Type": "application/json",
      Accept: "application/json, text/event-stream",
    },
    body: JSON.stringify({
      jsonrpc: "2.0",
      id: 1,
      method: "tools/call",
      params: { name: tool, arguments: inputs },
    }),
  });
  const { result } = await request.then((reply) => reply.json()).catch(() => ({}));
  if (!result) throw new Error("The MCP server didn't answer. Please try again.");
  if (!result.isError) return result.structuredContent;
  const why: string = result.content[0].text;
  return { error: why.replace(/^Error executing tool \w+: /, "") };
}
