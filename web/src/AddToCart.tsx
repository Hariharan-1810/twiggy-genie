import { useEffect, useRef, useState } from "react";
import { type Cart, call } from "./api";
import { Window } from "./Window";

type Props = {
  dish: { id: string; name: string };
  restaurant: string;
  cart?: Cart;
  onCart: (cart: Cart) => void;
  onChange: () => void;
};

/** "Add", and then minus, the number in the cart, and plus. The same on the dish cards, in the
 * menus and in the cart. Our server checks every change, like it does for an AI. */
export function AddToCart({ dish, restaurant, cart, onCart, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [asksToSwap, setAsksToSwap] = useState(false);
  const button = useRef<HTMLButtonElement>(null); // "Add", or plus once there is one
  const wasPressed = useRef(false);
  const quantity = cart?.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0;
  const isOtherCart = Boolean(cart?.items.length) && cart?.restaurant_name !== restaurant;

  // "Add" turns into plus and minus. The keyboard's place moves along, instead of getting lost.
  useEffect(() => {
    if (wasPressed.current) button.current?.focus();
    wasPressed.current = false;
  }, [quantity > 0]);

  // One change at a time, and each starts from the server's answer to the last one. Otherwise
  // a quick plus and minus would both count from the same old number.
  async function set(wanted: number, replace_cart = false) {
    if (busy) return;
    if (isOtherCart && !replace_cart) return setAsksToSwap(true);
    setAsksToSwap(false);
    setProblem("");
    setBusy(true);
    wasPressed.current = quantity === 0 || wanted === 0;
    try {
      const change = { dish_id: dish.id, quantity: wanted, replace_cart };
      onCart(await (await call("POST", "/cart", change)).json());
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
    onChange();
  }

  return (
    <>
      {quantity > 0 ? (
        <span className="stepper">
          <button
            aria-label={`One ${dish.name} less`}
            aria-disabled={busy} // a really disabled button would lose the keyboard's place
            onClick={() => set(quantity - 1)}
          >
            −
          </button>
          <span aria-label={`${quantity} in your cart`}>{quantity}</span>
          <button
            ref={button}
            aria-label={`One ${dish.name} more`}
            aria-disabled={busy}
            onClick={() => set(quantity + 1)}
          >
            +
          </button>
        </span>
      ) : (
        <button ref={button} className="add" disabled={busy || !cart} onClick={() => set(1)}>
          Add
          <span className="hidden"> {dish.name} to your cart</span>
        </button>
      )}
      {asksToSwap && (
        <Window
          title="Start a new cart?"
          onClose={() => setAsksToSwap(false)}
          footer={
            <>
              <button className="main" onClick={() => set(1, true)}>
                Start a new cart
              </button>
              <button onClick={() => setAsksToSwap(false)}>Keep my cart</button>
            </>
          }
        >
          <p>
            One order comes from one restaurant, and your cart is from {cart?.restaurant_name}. A new
            cart from {restaurant} empties it.
          </p>
        </Window>
      )}
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
    </>
  );
}
