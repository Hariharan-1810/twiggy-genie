import { renderToStaticMarkup } from "react-dom/server";
import { expect, test } from "vitest";
import type { Cart } from "./api";
import { isSameCart } from "./cards";
import { DishCards } from "./DishCards";
import { askedAbout, type Line, needsYes } from "./events";
import { type Pick, picks } from "./picks";

const dosa = { dish_id: "D1", name: "Masala Dosa", quantity: 3, price_rupees: 900 };
const cart = (quantity: number) =>
  ({ restaurant_name: "Chaat Hub 1", items: [{ ...dosa, quantity }] }) as unknown as Cart;

test("the second question for a big order is still about the previewed cart", () => {
  const lines: Line[] = [
    { kind: "user", text: "order it" },
    { kind: "tool", text: "preview_order", answer: { confirmation_id: "a", items: [dosa] } },
    { kind: "user", text: "yes" },
    { kind: "tool", text: "place_order", answer: { order_placed: false, second_confirmation_id: "b" } },
  ];
  expect(needsYes(lines)?.text).toBe("place_order");
  expect(isSameCart(cart(3), askedAbout(lines))).toBe(true);
  expect(isSameCart(cart(4), askedAbout(lines))).toBe(false);
});

test("an old search that the server left out of the saved chat shows no cards", () => {
  const lines: Line[] = [
    { kind: "user", text: "dosa" },
    { kind: "tool", text: "search_restaurants", answer: { note: "An old answer, left out." } },
    { kind: "genie", text: "Masala Dosa from Chaat Hub 1" },
  ];
  expect(picks(lines, 2)).toEqual([]);
});

const pick: Pick = {
  id: "D1",
  name: "Masala Dosa",
  restaurant: "Chaat Hub 1",
  price_rupees: 900,
  veg_type: "veg",
  spice_level: 2,
  rating: 4.5,
  eta_minutes: 25,
};
const shown = (now?: Cart) =>
  renderToStaticMarkup(<DishCards dishes={[pick]} cart={now} onCart={() => {}} onChange={() => {}} />);

test("a dish card shows what is in the cart, and can't add before the cart is known", () => {
  expect(shown()).toMatch(/<button class="add" disabled="">/);
  expect(shown()).toContain("₹900");
  expect(shown(cart(3))).toContain('aria-label="3 in your cart"');
  expect(shown(cart(3))).not.toContain('class="add"');
});
