import { useEffect, useState } from "react";
import { type Cart, call, type Order } from "./api";

const LOOK_AGAIN_AFTER = 10_000; // milliseconds

export type Basket = { cart?: Cart; setCart: (cart: Cart) => void; orders: Order[] };

/** The cart and the orders, straight from our server, for every page. Another AI, like Claude, can
 * change them at any time, so we look again every few seconds while the page is visible. A new
 * version number means: look now. */
export function useBasket(version: number): Basket {
  const [cart, setCart] = useState<Cart>();
  const [orders, setOrders] = useState<Order[]>([]);

  useEffect(() => {
    let isOld = false;
    async function look() {
      if (document.hidden) return;
      const [cartNow, ordersNow] = await Promise.all([
        call("GET", "/cart").then((reply) => reply.json()),
        call("GET", "/orders").then((reply) => reply.json()),
      ]);
      if (isOld) return; // A newer look has started, and answers can overtake each other.
      setCart(cartNow);
      setOrders(ordersNow);
    }
    const lookQuietly = () => void look().catch(() => {}); // The next look may work again.
    lookQuietly();
    const timer = setInterval(lookQuietly, LOOK_AGAIN_AFTER);
    addEventListener("focus", lookQuietly);
    document.addEventListener("visibilitychange", lookQuietly);
    return () => {
      isOld = true;
      clearInterval(timer);
      removeEventListener("focus", lookQuietly);
      document.removeEventListener("visibilitychange", lookQuietly);
    };
  }, [version]);

  return { cart, setCart, orders };
}
