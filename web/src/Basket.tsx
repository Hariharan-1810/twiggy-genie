import { useEffect, useRef, useState } from "react";
import { AddToCart } from "./AddToCart";
import { type Cart, type Order, rupees } from "./api";
import { cards, inWords, STEPS } from "./cards";
import { Icon } from "./Icon";

type Props = {
  cart?: Cart; // missing until the first look
  orders: Order[];
  onCart: (cart: Cart) => void;
  onChange: () => void;
  order: { label: string; go?: () => void }; // the button under the cart
};

/** The cart and the orders on their way, straight from our server and not from the AI. */
export function Basket({ cart, orders, onCart, onChange, order }: Props) {
  const [place, setPlace] = useState(0);
  const [isOpen, setIsOpen] = useState(false); // only matters on a phone
  const box = useRef<HTMLElement>(null);
  const all = cart ? cards(cart, orders) : [];

  // On a phone the open cart lies over the chat. A tap outside closes it, like a window.
  useEffect(() => {
    if (!isOpen) return;
    const press = (event: PointerEvent) => {
      if (!box.current?.contains(event.target as Node)) setIsOpen(false);
    };
    document.addEventListener("pointerdown", press);
    return () => document.removeEventListener("pointerdown", press);
  }, [isOpen]);

  // Something new always comes first, so show that.
  useEffect(() => setPlace(0), [all[0]?.id]);

  const now = Math.min(place, all.length - 1);
  const card = all[now];
  const onTheirWay = all.filter((one) => "order" in one).length;
  return (
    <section
      ref={box}
      className={`basket panel glass ${isOpen ? "" : "closed"}`}
      aria-label="Cart and orders"
    >
      <header>
        <h2>Cart and orders</h2>
        <span className="small" role="status">
          {!cart ? "Looking…" : !card ? "Empty" : all.length > 1 ? `${now + 1} of ${all.length}` : ""}
        </span>
        {onTheirWay > 0 && <span className="small closed-total">{onTheirWay} on the way</span>}
        {/* On a phone the cart is closed, so its total has to show that something was added. */}
        {cart && cart.items.length > 0 && (
          <strong className="closed-total">{rupees(cart.total_rupees)}</strong>
        )}
        <button
          className="toggle"
          aria-label={isOpen ? "Hide the cart" : "Show the cart"}
          aria-expanded={isOpen}
          onClick={() => setIsOpen(!isOpen)}
        >
          <Icon name={isOpen ? "up" : "down"} />
        </button>
      </header>
      <div className={all.length > 1 ? "flip" : "flip one"}>
        {all.length > 1 && (
          <button aria-label="Previous" disabled={now === 0} onClick={() => setPlace(now - 1)}>
            <Icon name="left" />
          </button>
        )}
        <div className="scroll">
          {cart && !card && (
            <p className="empty">
              {orders.length
                ? "Nothing in the cart, and nothing on the way. Past orders are in History."
                : "Nothing here yet. Your cart and the orders on their way show up here."}
            </p>
          )}
          {card && "cart" in card && (
            <CartCard
              cart={card.cart}
              onCart={onCart}
              onChange={onChange}
              order={{
                label: order.label,
                // Close the cart on a phone, so that Genie's answer can be seen.
                go: order.go && (() => (setIsOpen(false), order.go?.())),
              }}
            />
          )}
          {card && "order" in card && <OrderCard key={card.id} order={card.order} />}
        </div>
        {all.length > 1 && (
          <button
            aria-label="Next"
            disabled={now === all.length - 1}
            onClick={() => setPlace(now + 1)}
          >
            <Icon name="right" />
          </button>
        )}
      </div>
    </section>
  );
}

type CartProps = { cart: Cart } & Omit<Props, "orders">;

function CartCard({ cart, onCart, onChange, order }: CartProps) {
  return (
    <div className="card">
      <header>
        <h3>{cart.restaurant_name}</h3>
        <span className="small">
          Your cart{cart.eta_minutes !== null && `, about ${cart.eta_minutes} min`}
        </span>
      </header>
      <ul className="lines">
        {cart.items.map((item) => (
          <li key={item.dish_id}>
            <span>{item.name}</span>
            <AddToCart
              dish={{ id: item.dish_id, name: item.name }}
              restaurant={cart.restaurant_name ?? ""}
              cart={cart}
              onCart={onCart}
              onChange={onChange}
            />
            <span>{rupees(item.quantity * item.price_rupees)}</span>
          </li>
        ))}
      </ul>
      <div className="foot">
        {cart.problems.map((one) => (
          <p key={one} className="problem">
            {one}
          </p>
        ))}
        <div className="total">
          <strong>{rupees(cart.total_rupees)}</strong>
          <button
            className="main"
            disabled={!order.go}
            onClick={order.go}
          >
            {order.label}
          </button>
        </div>
      </div>
    </div>
  );
}

function OrderCard({ order }: { order: Order }) {
  const now = STEPS.indexOf(order.status);
  return (
    <div className="card">
      <header>
        <h3>{order.restaurant_name}</h3>
        <span className="small">About {order.minutes_left} min left</span>
      </header>
      <ol className="steps">
        {STEPS.map((step, index) => (
          <li
            key={step}
            className={index <= now ? "done" : ""}
            aria-current={index === now ? "step" : undefined}
          >
            {inWords(step)}
          </li>
        ))}
      </ol>
      <ul className="lines">
        {order.items.map((item) => (
          <li key={item.dish_id} className="plain">
            <span>
              {item.quantity} × {item.name}
            </span>
            <span>{rupees(item.quantity * item.price_rupees)}</span>
          </li>
        ))}
      </ul>
      <div className="foot">
        <div className="total">
          <span>Total</span>
          <strong>{rupees(order.total_rupees)}</strong>
        </div>
      </div>
    </div>
  );
}
