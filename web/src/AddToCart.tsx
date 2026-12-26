import { useState } from "react";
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
  const quantity = cart?.items.find((item) => item.dish_id === dish.id)?.quantity ?? 0;
  const isOtherCart = Boolean(cart?.items.length) && cart?.restaurant_name !== restaurant;

  // One change at a time, and each starts from the server's answer to the last one. Otherwise
  // a quick plus and minus would both count from the same old number.
  async function set(wanted: number, replace_cart = false) {
    if (isOtherCart && !replace_cart) return setAsksToSwap(true);
    setAsksToSwap(false);
    setProblem("");
    setBusy(true);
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
            disabled={busy}
            onClick={() => set(quantity - 1)}
          >
            −
          </button>
          <span aria-label={`${quantity} in your cart`}>{quantity}</span>
          <button
            aria-label={`One ${dish.name} more`}
            disabled={busy}
            onClick={() => set(quantity + 1)}
          >
            +
          </button>
        </span>
      ) : (
        <button className="add" disabled={busy || !cart} onClick={() => set(1)}>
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
