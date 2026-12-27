import { expect, test } from "vitest";
import type { Cart, Order } from "./api";
import { asRequest, cards, inWords, isSameCart, whatChanged } from "./cards";

const dosa = { dish_id: "D1", name: "Masala Dosa", quantity: 2, price_rupees: 100 };
const cart = (items = [dosa]) => ({ items, total_rupees: 200 }) as unknown as Cart;
const order = (order_id: string, status: string) =>
  ({ order_id, status, items: [dosa], restaurant_name: "Chaat Hub 1" }) as Order;

test("the cart comes first, then every order that is on its way", () => {
  const orders = [order("o2", "PLACED"), order("o1", "OUT_FOR_DELIVERY")];
  expect(cards(cart(), orders).map((card) => card.id)).toEqual(["cart", "o2", "o1"]);
});

test("delivered and cancelled orders are not shown, and neither is an empty cart", () => {
  expect(cards(cart([]), [order("o1", "DELIVERED"), order("o2", "CANCELLED")])).toEqual([]);
});

test("a yes is only offered for exactly the cart that was asked about", () => {
  const idli = { ...dosa, dish_id: "D2" };
  expect(isSameCart(cart([dosa, idli]), [idli, dosa])).toBe(true);
  expect(isSameCart(cart([{ ...dosa, quantity: 3 }]), [dosa])).toBe(false);
  expect(isSameCart(cart([dosa, idli]), [dosa])).toBe(false);
  expect(isSameCart(cart([]), [dosa])).toBe(false);
});

test("a past order becomes a sentence for Genie", () => {
  expect(asRequest(order("o1", "DELIVERED"))).toBe("2 Masala Dosa from Chaat Hub 1");
  expect(inWords("OUT_FOR_DELIVERY")).toBe("Out for delivery");
});

test("a new status becomes a line in the chat, and nothing else does", () => {
  const before = [order("o1", "PREPARING"), order("o2", "PLACED")];
  const now = [order("o3", "PLACED"), order("o1", "OUT_FOR_DELIVERY"), order("o2", "PLACED")];
  expect(whatChanged(before, now)).toEqual(["Your order from Chaat Hub 1 is out for delivery."]);
  expect(whatChanged(now, now)).toEqual([]);
  expect(whatChanged([order("o1", "PLACED")], [order("o1", "DELIVERED")])).toEqual([
    "Your order from Chaat Hub 1 has arrived. Enjoy your food!",
  ]);
});
