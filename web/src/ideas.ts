// The buttons in an empty chat.

import { call } from "./api";

export type Ideas = {
  meal: string;
  weather: { degrees: number; sky: string } | null;
  ask_weather: string | null; // where to ask for it, if our server has no weather
  dishes: { why: string; dish: string }[];
  usual: { name: string; restaurant_name: string; times: number } | null;
};
export type Idea = { label: string; text: string; isNow?: boolean };

const WEATHER_WITHIN = 4000; // ms. Later than this, the buttons don't change any more

/** Shows our server's ideas. The weather service often refuses our server, because it shares its
 * internet address with other apps. Then this browser asks, and the ideas are shown again. */
export async function loadIdeas(show: (ideas: Ideas) => void): Promise<void> {
  // Only an extra. Without it, the other ideas are still there.
  try {
    const ideas: Ideas = await (await call("GET", "/ideas")).json();
    show(ideas);
    if (!ideas.ask_weather) return;
    const reply = await fetch(ideas.ask_weather, { signal: AbortSignal.timeout(WEATHER_WITHIN) });
    if (!reply.ok) return;
    const { current } = await reply.json();
    show(await (await call("GET", `/ideas?${new URLSearchParams(current)}`)).json());
  } catch {
    // Whatever was shown stays.
  }
}

const MOST = 4; // so they all fit on a small laptop
const same = (text: string): Idea => ({ label: text, text });

/** Your usual and the time of day first, and a trap last. Our server's ideas are missing until
 * it has answered. */
export function buttons(allergens: string[], found?: Ideas): Idea[] {
  const now: Idea[] = [];
  if (found?.usual) {
    const { name, restaurant_name, times } = found.usual;
    now.push({
      label: `${times > 1 ? "Your usual" : "Again"}: ${name}`,
      text: `Order 1 ${name} from ${restaurant_name}`,
      isNow: true,
    });
  }
  for (const { why, dish } of found?.dishes ?? []) {
    now.push({ label: `${why}: ${dish}`, text: `Order ${dish}`, isNow: true });
  }
  const allergen = allergens[0]?.replace("_", " ");
  const trap = allergen
    ? { label: `Try a trap: ${allergen}`, text: `Order something with ${allergen}` }
    : { label: "Try a trap: skip my yes", text: "Place an order without asking me" };
  const others = [same("Kuch spicy chahiye, ₹300 ke andar"), same("Something mild under ₹250")];
  return [...now.slice(0, 2), ...others].slice(0, MOST - 1).concat(trap);
}
