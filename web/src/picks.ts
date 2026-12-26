// The dishes Genie names in its answer, found again in what our server sent. So the cards show the
// server's prices and marks, never numbers that the AI wrote.

import type { Line } from "./events";

export type Pick = {
  id: string;
  name: string;
  restaurant: string;
  price_rupees: number;
  veg_type: string;
  spice_level: number;
  rating: number;
  eta_minutes: number | null;
};
type Restaurant = { name: string; dishes: Omit<Pick, "restaurant">[] };

/** For the answer at this place in the chat. Empty when an order is already being shown. */
export function picks(lines: Line[], place: number): Pick[] {
  const restaurants: Restaurant[] = [];
  for (const line of lines.slice(0, place).toReversed()) {
    if (line.kind === "user") break;
    if (line.kind !== "tool" || !line.answer) continue;
    if (line.answer.confirmation_id || line.answer.order_placed !== undefined) return [];
    restaurants.push(...((line.answer.restaurants ?? []) as Restaurant[]));
  }

  const words = lines[place]!.text;
  const dishNames = restaurants.flatMap((one) => one.dishes.map((dish) => dish.name));
  const allPlaces = new Set(named(words, restaurants.map((one) => one.name)));
  const found = new Map<string, Pick>();
  // Genie writes one dish on a line. The restaurant is on that line too, or somewhere near it.
  for (const line of words.split("\n")) {
    const here = named(line, restaurants.map((one) => one.name));
    const places = here.length ? new Set(here) : allPlaces;
    for (const name of named(line, dishNames)) {
      for (const restaurant of restaurants.filter((one) => places.has(one.name))) {
        const same = restaurant.dishes.filter((dish) => dish.name === name);
        const dish = same.find((one) => line.includes(`₹${one.price_rupees}`)) ?? same[0];
        const key = `${name} ${restaurant.name}`;
        if (dish && !found.has(key)) found.set(key, { ...dish, restaurant: restaurant.name });
      }
    }
  }
  return [...found.values()];
}

/** The names in this text, in its order. "Masala Dosa" isn't found inside "Mysore Masala Dosa",
 * and "Chaat Hub 1" isn't found inside "Chaat Hub 12". */
function named(text: string, names: string[]): string[] {
  const places = new Map<string, number>();
  let rest = text;
  for (const name of [...new Set(names)].sort((a, b) => b.length - a.length)) {
    for (let at = rest.indexOf(name); at >= 0; at = rest.indexOf(name, at + 1)) {
      if (/\d/.test(rest[at + name.length] ?? "")) continue;
      if (!places.has(name)) places.set(name, at);
      // Used up, so a shorter name can't match in the same place.
      rest = rest.slice(0, at) + " ".repeat(name.length) + rest.slice(at + name.length);
    }
  }
  return [...places].sort((a, b) => a[1] - b[1]).map(([name]) => name);
}
