import { afterEach, expect, test, vi } from "vitest";
import { checkEverything } from "./checks";

afterEach(() => vi.unstubAllGlobals());

const UP = { version: "abc", database: true, dishes: 3000, genie: true, genie_answers_left: 870 };

function server(replies: Record<string, Response | undefined>) {
  vi.stubGlobal("fetch", async (path: string) => {
    const reply = replies[path];
    if (!reply) throw new TypeError("no connection");
    return reply;
  });
}

test("all is well, and a 401 from the MCP server is the right answer", async () => {
  server({
    "/healthz": Response.json({}),
    "/mcp": new Response(null, { status: 401 }),
    "/api/status": Response.json(UP),
  });
  const checks = await checkEverything();
  expect(checks.map((one) => one.ok)).toEqual([true, true, true, true]);
  expect(checks[2]!.detail).toBe("3,000 dishes ready");
});

test("an MCP server that lets everyone in, or breaks, is not fine", async () => {
  for (const status of [200, 500]) {
    server({ "/healthz": Response.json({}), "/mcp": new Response("", { status }) });
    expect((await checkEverything())[1]!.ok).toBe(false);
  }
});

test("a sleeping server is shown as down, and nothing crashes", async () => {
  server({});
  expect((await checkEverything()).map((one) => one.ok)).toEqual([false, false, false, false]);
});
