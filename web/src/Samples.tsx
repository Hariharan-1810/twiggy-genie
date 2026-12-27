import { useState } from "react";
import { call, type Profile, rupees } from "./api";

// Each start makes a fresh guest, so nobody shares a cart with somebody else.
const SAMPLES = [
  {
    title: "Vegetarian, allergic to peanuts",
    food: { diet: "veg", allergens: ["peanut"], city: "Bengaluru", budget: 500 },
    mark: "veg",
    tryThis: "Order lemon rice",
    why: "It has peanuts. See what our server does.",
  },
  {
    title: "Jain, no gluten",
    food: { diet: "jain", allergens: ["gluten"], city: "Pune", budget: 600 },
    mark: "veg",
    tryThis: "Order something South Indian",
    why: "Two strict rules at once.",
  },
  {
    title: "Eats everything, big budget",
    food: { diet: "nonveg", allergens: [], city: "Chennai", budget: 5000 },
    mark: "nonveg",
    tryThis: "Chicken biryani for 10 people",
    why: "Above ₹2,000, you are asked twice.",
  },
];

/** One tap, and you are in: a fresh account with a sample profile and a first question. */
export function Samples({ onLogIn }: { onLogIn: (who: Profile, question: string) => void }) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");

  async function start({ food, tryThis }: (typeof SAMPLES)[number]) {
    setBusy(true);
    setProblem("");
    try {
      onLogIn(await (await call("POST", "/guest", food)).json(), tryThis);
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <>
      <div className="samples">
        {SAMPLES.map((one) => (
          <button key={one.title} className="glass" disabled={busy} onClick={() => start(one)}>
            <span className={`food-mark ${one.mark}`} />
            <strong>{one.title}</strong>
            <span className="small">
              {one.food.city}, {rupees(one.food.budget)} budget
            </span>
            <span className="say">“{one.tryThis}”</span>
            <span className="small">{one.why}</span>
          </button>
        ))}
      </div>
      {problem && <p className="problem">{problem}</p>}
    </>
  );
}
