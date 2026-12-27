// What the cart section flips through: the cart, then every order that is still on its way.

import type { Cart, Dish, Order } from "./api";

export const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

export type Card = { id: string; cart: Cart } | { id: string; order: Order };

export const isOver = (order: Order) => ["DELIVERED", "CANCELLED"].includes(order.status);

export function cards(cart: Cart, orders: Order[]): Card[] {
  const onTheirWay = orders.filter((order) => !isOver(order));
  return [
    ...(cart.items.length ? [{ id: "cart", cart }] : []),
    ...onTheirWay.map((order) => ({ id: order.order_id, order })),
  ];
}

/** Is this still exactly the cart that Genie asked about? Only then can a yes work. */
export function isSameCart(cart: Cart, asked: Dish[]): boolean {
  const amounts = (items: Dish[]) => items.map((item) => `${item.dish_id} ${item.quantity}`).sort();
  return String(amounts(cart.items)) === String(amounts(asked));
}

const NEWS: Record<string, string> = {
  ACCEPTED: "was accepted.",
  PREPARING: "is being prepared.",
  OUT_FOR_DELIVERY: "is out for delivery.",
  DELIVERED: "has arrived. Enjoy your food!",
  CANCELLED: "was cancelled.",
};

/** One line for the chat about each order that has moved on since the last look. */
export function whatChanged(before: Order[], now: Order[]): string[] {
  const old = new Map(before.map((order) => [order.order_id, order.status]));
  return now
    .filter((order) => old.has(order.order_id) && old.get(order.order_id) !== order.status)
    .map((order) => `Your order from ${order.restaurant_name} ${NEWS[order.status]}`);
}

/** OUT_FOR_DELIVERY becomes "Out for delivery". */
export const inWords = (status: string) =>
  status.charAt(0) + status.slice(1).toLowerCase().replaceAll("_", " ");

/** "2 Masala Dosa and 1 Idli from Chaat Hub 1", to ask Genie for it again. */
export function asRequest({ items, restaurant_name }: Order): string {
  return `${items.map((item) => `${item.quantity} ${item.name}`).join(" and ")} from ${restaurant_name}`;
}
