import { expect, test } from "vitest";
import type { Line } from "./events";
import { picks } from "./picks";

const dish = (id: string, name: string) => ({ id, name, price_rupees: 100 });
const search: Line = {
  kind: "tool",
  text: "search_restaurants",
  answer: {
    restaurants: [
      { name: "Chaat Hub 1", dishes: [dish("D1", "Masala Dosa"), dish("D2", "Rava Upma")] },
      { name: "Dragon Hub 4", dishes: [dish("D3", "Masala Dosa")] },
    ],
  },
};
const user: Line = { kind: "user", text: "dosa" };
const genie = (text: string): Line => ({ kind: "genie", text });
const ids = (lines: Line[]) => picks(lines, lines.length - 1).map((one) => one.id);

test("only the dishes Genie names become cards, in its own order", () => {
  expect(ids([user, search, genie("**Masala Dosa** from **Chaat Hub 1**")])).toEqual(["D1"]);
  const both = "Rava Upma or Masala Dosa, both from Chaat Hub 1";
  expect(ids([user, search, genie(both)])).toEqual(["D2", "D1"]);
});

test("the price comes from the server, not from Genie's words", () => {
  const lines = [user, search, genie("Masala Dosa from Chaat Hub 1 for ₹5")];
  expect(picks(lines, 2)[0]).toMatchObject({ price_rupees: 100, restaurant: "Chaat Hub 1" });
});

test("no cards for an older question, or next to an order that waits for a yes", () => {
  const answer = genie("Masala Dosa from Chaat Hub 1");
  const preview: Line = { kind: "tool", text: "preview_order", answer: { confirmation_id: "c" } };
  expect(ids([user, search, genie("Hm?"), user, answer])).toEqual([]);
  expect(ids([user, search, preview, answer])).toEqual([]);
});

function found(...places: [string, ...[string, string, number?][]][]): Line {
  const restaurants = places.map(([name, ...dishes]) => ({
    name,
    dishes: dishes.map(([id, dishName, price_rupees = 100]) => ({ id, name: dishName, price_rupees })),
  }));
  return { kind: "tool", text: "search_restaurants", answer: { restaurants } };
}

test("a name inside a longer name is not a second dish", () => {
  const royal = found(["Royal Darbar 61", ["D1", "Pav Bhaji"], ["D2", "Pav Bhaji (Large)"]]);
  expect(ids([user, royal, genie("* **Pav Bhaji (Large)** from Royal Darbar 61")])).toEqual(["D2"]);

  const dosas = found(["Sweet Corner 85", ["D3", "Masala Dosa"], ["D4", "Mysore Masala Dosa"]]);
  expect(ids([user, dosas, genie("Mysore Masala Dosa from Sweet Corner 85")])).toEqual(["D4"]);
});

test("a dish belongs to the restaurant on its own line", () => {
  const two = found(
    ["Chaat Hub 1", ["D1", "Idli"], ["D2", "Dosa"]],
    ["Chaat Hub 12", ["D3", "Idli"], ["D4", "Dosa"]],
  );
  expect(ids([user, two, genie("1. Idli from Chaat Hub 12\n2. Dosa from Chaat Hub 1")])).toEqual([
    "D3",
    "D2",
  ]);
  // Some models write the restaurant on the next line.
  expect(ids([user, two, genie("**Idli**\n- at Chaat Hub 12")])).toEqual(["D3"]);
});

test("of two dishes with the same name, the one with the price Genie named", () => {
  const same = found(["Sweet Corner 85", ["D1", "Medu Vada", 409], ["D2", "Medu Vada", 341]]);
  expect(ids([user, same, genie("Medu Vada from Sweet Corner 85, ₹341")])).toEqual(["D2"]);
});
