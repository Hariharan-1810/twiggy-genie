import { useEffect, useState } from "react";
import { type Cart, call, type Order } from "./api";
import { isOver } from "./cards";

const LOOK_AGAIN_AFTER = 20_000; // milliseconds

/** The cart and the orders, straight from our server. A new version number means: look again. */
export function useBasket(version: number) {
  const [cart, setCart] = useState<Cart>();
  const [orders, setOrders] = useState<Order[]>([]);
  const onTheirWay = orders.some((order) => !isOver(order));

  useEffect(() => {
    let isOld = false;
    async function look() {
      const [cartNow, ordersNow] = await Promise.all([
        call("GET", "/cart").then((reply) => reply.json()),
        call("GET", "/orders").then((reply) => reply.json()),
      ]);
      if (isOld) return; // A newer look has started, and answers can overtake each other.
      setCart(cartNow);
      setOrders(ordersNow);
    }
    const lookQuietly = () => look().catch(() => {}); // The chat already reports lost connections.
    lookQuietly();
    // Coming back from Claude, for example, which may have changed the cart.
    const comeBack = () => document.hidden || lookQuietly();
    document.addEventListener("visibilitychange", comeBack);
    const timer = onTheirWay ? setInterval(comeBack, LOOK_AGAIN_AFTER) : undefined;
    return () => {
      isOld = true;
      document.removeEventListener("visibilitychange", comeBack);
      clearInterval(timer);
    };
  }, [version, onTheirWay]);

  return { cart, setCart, orders };
}
