// The buttons in an empty chat.

export type Ideas = {
  meal: string;
  weather: { degrees: number; sky: string } | null;
  dishes: { why: string; dish: string }[];
  usual: { name: string; restaurant_name: string; times: number } | null;
};
export type Idea = { label: string; text: string; isNow?: boolean };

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
