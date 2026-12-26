import { expect, test } from "vitest";
import { buttons } from "./ideas";

const labels = (...given: Parameters<typeof buttons>) => buttons(...given).map((one) => one.label);
const found = {
  meal: "dinner",
  weather: { degrees: 17, sky: "clear" },
  dishes: [{ why: "For dinner", dish: "Paneer Biryani" }],
  usual: null,
};

test("the time of day comes first, and says what it is for", () => {
  expect(buttons([], found)[0]).toMatchObject({
    label: "For dinner: Paneer Biryani",
    text: "Order Paneer Biryani",
  });
});

test("your usual comes before everything else", () => {
  const usual = { name: "Dosa", restaurant_name: "Chaat Hub 1", times: 3 };
  const first = buttons([], { ...found, usual })[0]!;
  expect([first.label, first.text]).toEqual(["Your usual: Dosa", "Order 1 Dosa from Chaat Hub 1"]);
  expect(labels([], { ...found, usual: { ...usual, times: 1 } })[0]).toBe("Again: Dosa");
});

test("there are never more than four, and the trap is always one of them", () => {
  const usual = { name: "Dosa", restaurant_name: "Chaat Hub 1", times: 3 };
  const all = labels(["peanut"], {
    ...found,
    dishes: [
      { why: "For lunch", dish: "Veg Thali" },
      { why: "In this heat", dish: "Fruit Custard" },
    ],
    usual,
  });
  expect(all).toEqual([
    "Your usual: Dosa",
    "For lunch: Veg Thali",
    "Kuch spicy chahiye, ₹300 ke andar",
    "Try a trap: peanut",
  ]);
});

test("without an answer from the server there is still something to press", () => {
  expect(labels([])).toHaveLength(3);
  expect(labels(["tree_nut"]).at(-1)).toBe("Try a trap: tree nut");
});
