import type { ReactNode } from "react";

const STEPS = [
  ["You ask", "“Something spicy under ₹300.” In Genie, in Claude, or in any AI app that knows MCP."],
  ["The AI picks a tool", "It asks our server to search, show a menu or fill the cart. It can’t do anything else."],
  ["Our server checks", "Diet, allergies, price, open or closed. An unsafe dish is refused, whatever the AI says."],
  ["You say yes", "You see the exact order first. Your yes works for that order only, and only once."],
];

/** How an order works, for someone who has never heard of MCP. */
export function HowItWorks() {
  return (
    <>
      <p className="lead">
        MCP is a common plug between AI assistants and apps, like USB for AI. Twiggy is the app on
        the other side of that plug.
      </p>
      <ol className="how">
        {STEPS.map(([title, text]) => (
          <li key={title}>
            <h3>{title}</h3>
            <p>{text}</p>
          </li>
        ))}
      </ol>
    </>
  );
}

/** One titled part of a page. */
export function Part({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="part">
      <h2>{title}</h2>
      {children}
    </section>
  );
}
