// Looks at each part of our server, the way a visitor's browser really reaches it.

export type Check = { name: string; ok: boolean; detail: string };

type Told = {
  version: string;
  database: boolean;
  dishes: number;
  genie: boolean;
  genie_answers_left: number;
};

async function timed(path: string, options?: RequestInit) {
  const started = performance.now();
  const reply = await fetch(path, { cache: "no-store", ...options }).catch(() => undefined);
  return { reply, ms: Math.round(performance.now() - started) };
}

export async function checkEverything(): Promise<Check[]> {
  const [site, mcp, status] = await Promise.all([
    timed("/healthz"),
    timed("/mcp", { method: "POST" }),
    timed("/api/status"),
  ]);
  const told: Told | undefined = status.reply?.ok ? await status.reply.json() : undefined;
  // Without a key our MCP server must say 401. Any other answer means something is wrong.
  const mcpAnswers = mcp.reply?.status === 401;
  return [
    {
      name: "Website",
      ok: Boolean(site.reply?.ok),
      detail: site.reply?.ok ? `Answers in ${site.ms} ms` : "Doesn’t answer",
    },
    {
      name: "MCP server",
      ok: mcpAnswers,
      detail: mcpAnswers ? `Answers in ${mcp.ms} ms, and asks for a key` : "Doesn’t answer as it should",
    },
    {
      name: "Database",
      ok: Boolean(told?.database),
      detail: told?.database ? `${told.dishes.toLocaleString("en-IN")} dishes ready` : "Can’t be reached",
    },
    {
      name: "Genie’s AI",
      ok: Boolean(told?.genie),
      detail: told?.genie
        ? `Up to ${told.genie_answers_left} more requests today, shared by everyone`
        : "Not available. You can still order with your own AI",
    },
  ];
}
