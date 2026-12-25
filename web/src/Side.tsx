import { useEffect, useState } from "react";
import { call, type Cart, type Order, type Profile, rupees } from "./api";
import { Dishes } from "./ToolStep";

const STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];
const LOOK_AGAIN_AFTER = 20_000; // milliseconds

/** The cart and the latest order, straight from the shop and not from what Genie says. */
export function Side({ toolsUsed, profile }: { toolsUsed: number; profile: Profile }) {
  const [cart, setCart] = useState<Cart>();
  const [order, setOrder] = useState<Order | null>(null);
  const [isWide] = useState(() => matchMedia("(min-width: 900px)").matches);
  const onItsWay = order !== null && !["DELIVERED", "CANCELLED"].includes(order.status);

  // Look again after every tool Genie used, and after a change of the profile.
  useEffect(() => {
    let isOld = false;
    async function look() {
      const [cartNow, orderNow] = await Promise.all([
        call("GET", "/cart").then((reply) => reply.json()),
        call("GET", "/orders/latest").then((reply) => reply.json()),
      ]);
      if (isOld) return; // A newer look has started, and answers can overtake each other.
      setCart(cartNow);
      setOrder(orderNow);
    }
    const lookQuietly = () => look().catch(() => {}); // The chat already reports lost connections.
    lookQuietly();
    const timer = onItsWay ? setInterval(() => document.hidden || lookQuietly(), LOOK_AGAIN_AFTER) : undefined;
    return () => {
      isOld = true;
      clearInterval(timer);
    };
  }, [toolsUsed, profile, onItsWay]);

  if (!cart) return <aside className="side" />;
  return (
    <details className="side" open={isWide}>
      <summary>
        {isWide || !onItsWay ? "Your cart" : `Your cart, and an order: ${inWords(order.status)}`}
        <span>{rupees(cart.total_rupees)}</span>
      </summary>
      <div>
        {cart.items.length ? (
          <>
            <p>{cart.restaurant_name}</p>
            <ul>
              <Dishes items={cart.items} />
            </ul>
            {cart.eta_minutes !== null && <p className="small">About {cart.eta_minutes} minutes</p>}
          </>
        ) : (
          <p className="small">Empty. Ask Genie for something tasty.</p>
        )}
        {cart.problems.map((problem) => (
          <p key={problem} className="problem">
            {problem}
          </p>
        ))}
        {order && (
          <>
            <h2>Latest order</h2>
            <p>
              {order.restaurant_name}, {rupees(order.total_rupees)}
            </p>
            {order.status !== "CANCELLED" && (
              <progress value={STEPS.indexOf(order.status) + 1} max={STEPS.length} />
            )}
            <p>
              <strong>{inWords(order.status)}</strong>
              {onItsWay && `, about ${order.minutes_left} min left`}
            </p>
          </>
        )}
      </div>
    </details>
  );
}

/** OUT_FOR_DELIVERY becomes "Out for delivery". */
const inWords = (status: string) =>
  status.charAt(0) + status.slice(1).toLowerCase().replaceAll("_", " ");
