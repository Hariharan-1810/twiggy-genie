import { useEffect, useState } from "react";
import { type Call, McpCall } from "./McpCall";

type Step = { user: string } | { genie: string } | Call;

const cart = (total_rupees: number, quantity: number) => ({
  items: [{ quantity, name: "Masala Dosa" }],
  total_rupees,
});

// An example, not live. The answers are worded the way our server words them.
const STEPS: Step[] = [
  { user: "Lemon rice for lunch, under ₹300" },
  {
    tool: "add_to_cart",
    inputs: { dish_id: "D0010" },
    answer: { error: "Not added. Lemon Rice contains peanut, one of your allergens." },
  },
  {
    tool: "search_restaurants",
    inputs: { max_price: 300 },
    answer: { total_restaurants: 14, hidden_dishes: 31 },
  },
  { genie: "Lemon rice has peanuts, so I can’t order it for you. A Masala Dosa for ₹240 instead?" },
  { user: "Yes, make it two" },
  { tool: "add_to_cart", inputs: { dish_id: "D0018", quantity: 2 }, answer: cart(480, 2) },
  { tool: "preview_order", answer: cart(480, 2) },
  { genie: "2 Masala Dosas for ₹480. Shall I place this order?" },
  { user: "Yes" },
  { tool: "place_order", inputs: { confirmation_id: "4uxDkqLws7" }, answer: { order_placed: true } },
];
const PAUSE = 1300; // milliseconds between two steps
const REST = 4; // steps to wait at the end, before it starts again

/** One order from both sides: what people read, and what our server does. */
export function Demo() {
  const [shown, setShown] = useState(STEPS.length);

  useEffect(() => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    setShown(1);
    const timer = setInterval(
      () => setShown((before) => (before >= STEPS.length + REST ? 1 : before + 1)),
      PAUSE,
    );
    return () => clearInterval(timer);
  }, []);

  // Everything is on the page from the start and only becomes visible, so nothing jumps.
  const look = (index: number) => (index < shown ? "step shown" : "step");
  return (
    <figure className="demo glass">
      <div>
        <h2>What you see</h2>
        {STEPS.map((step, index) =>
          "tool" in step ? null : (
            <p key={index} className={`${look(index)} ${"user" in step ? "user" : "genie"}`}>
              {"user" in step ? step.user : step.genie}
            </p>
          ),
        )}
      </div>
      <div>
        <h2>What our MCP server does</h2>
        {STEPS.map((step, index) =>
          "tool" in step ? (
            <div key={index} className={look(index)}>
              <McpCall {...step} isExample />
            </div>
          ) : null,
        )}
      </div>
      <figcaption className="small">An example order by a vegetarian with a peanut allergy</figcaption>
    </figure>
  );
}
