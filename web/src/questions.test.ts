import { afterEach, expect, test, vi } from "vitest";
import { type Answer, callTool } from "./mcp";
import { WHAT_IFS } from "./questions";

afterEach(() => vi.unstubAllGlobals());

function serverSays(body: unknown) {
  const fetch = vi.fn(async (_url: string, _request: RequestInit) => Response.json(body));
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

test("a tool is used with the key, and its answer comes back", async () => {
  const fetch = serverSays({ result: { isError: false, structuredContent: { total_rupees: 5 } } });

  expect(await callTool("tg_key", "view_cart", {})).toEqual({ total_rupees: 5 });

  const [url, request] = fetch.mock.calls[0]!;
  expect(url).toBe("/mcp");
  expect(request.headers).toMatchObject({ Authorization: "Bearer tg_key" });
  expect(JSON.parse(request.body as string)).toMatchObject({
    method: "tools/call",
    params: { name: "view_cart", arguments: {} },
  });
});

test("a refusal is an answer, without the MCP library's own words", async () => {
  const text = "Error executing tool place_order: Not ordered. That id isn't valid.";
  serverSays({ result: { isError: true, content: [{ type: "text", text }] } });
  expect(await callTool("k", "place_order", {})).toEqual({
    error: "Not ordered. That id isn't valid.",
  });
});

test("no usable answer is a problem, not a refusal", async () => {
  serverSays({ error: "Too many calls" });
  await expect(callTool("k", "view_cart", {})).rejects.toThrow("didn't answer");
});

test("without internet it says so in plain words", async () => {
  vi.stubGlobal("fetch", async () => {
    throw new TypeError("Failed to fetch");
  });
  await expect(callTool("k", "view_cart", {})).rejects.toThrow("didn't answer");
});

test("a yes that is sent twice uses the same id both times", async () => {
  const calls: [string, Answer][] = [];
  const shop: Record<string, Answer> = {
    search_restaurants: {
      restaurants: [
        { id: "R1", accepting_orders: false, dishes: [{ id: "CLOSED" }] },
        { id: "R2", accepting_orders: true, dishes: [{ id: "DOSA" }] },
      ],
    },
    preview_order: { confirmation_id: "c1" },
  };
  const twice = WHAT_IFS.find((one) => one.question.includes("twice"))!;

  await twice.run(
    async (tool, inputs) => {
      calls.push([tool, inputs]);
      return shop[tool] ?? {};
    },
    () => {},
  );

  expect(calls.slice(1)).toEqual([
    ["add_to_cart", { dish_id: "DOSA", quantity: 1 }],
    ["preview_order", {}],
    ["place_order", { confirmation_id: "c1" }],
    ["place_order", { confirmation_id: "c1" }],
  ]);
});
