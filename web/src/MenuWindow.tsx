import { useEffect, useState } from "react";
import { AddToCart } from "./AddToCart";
import { call, rupees } from "./api";
import type { Basket } from "./useBasket";
import { Window } from "./Window";

type Dish = {
  id: string;
  name: string;
  price_rupees: number;
  veg_type: string;
  spice_level: number;
  rating: number;
  safe_for_you: boolean;
  why_not: string[];
};
type Menu = {
  name: string;
  cuisine: string;
  description: string;
  accepting_orders: boolean;
  dishes: Dish[];
};
type Props = {
  restaurantId: string;
  basket: Basket;
  onAdded: () => void;
  onClose: () => void;
};

/** One menu. Unsafe dishes stay visible, with the reason instead of a button. */
export function MenuWindow({ restaurantId, basket: { cart, setCart }, onAdded, onClose }: Props) {
  const [menu, setMenu] = useState<Menu>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    call("GET", `/restaurants/${restaurantId}/menu`)
      .then((reply) => reply.json())
      .then(setMenu)
      .catch((error: Error) => setProblem(error.message));
  }, []);

  const isOtherCart = Boolean(cart?.items.length && menu && cart.restaurant_name !== menu.name);
  const dishes = menu?.dishes.toSorted((a, b) => Number(b.safe_for_you) - Number(a.safe_for_you));
  const canOrder = cart && !isOtherCart && cart.items.length > 0;
  return (
    <Window
      title={menu?.name ?? "Opening the menu…"}
      onClose={onClose}
      isWide
      footer={
        (problem || canOrder) && (
          <>
            {problem && (
              <p className="problem" role="alert">
                {problem}
              </p>
            )}
            {canOrder && (
              <a className="button main" href="#genie">
                {rupees(cart.total_rupees)} in your cart. Go to Genie to order
              </a>
            )}
          </>
        )
      }
    >
      <p className="small">{menu?.description}</p>
      {menu && !menu.accepting_orders && (
        <p className="reminder">This restaurant is closed, so you can’t order here now.</p>
      )}
      <ul className="menu">
        {dishes?.map((dish) => (
          <li key={dish.id} className={dish.safe_for_you ? "" : "unsafe"}>
            <span className={`food-mark ${dish.veg_type}`} />
            <div>
              <h3>{dish.name}</h3>
              <p className="small">
                {dish.safe_for_you
                  ? `★ ${dish.rating}, spice ${dish.spice_level}/5`
                  : `Not for you: ${dish.why_not.join(", ")}`}
              </p>
            </div>
            <span>{rupees(dish.price_rupees)}</span>
            {dish.safe_for_you && menu?.accepting_orders && (
              <AddToCart
                dish={dish}
                restaurant={menu.name}
                cart={cart}
                onCart={setCart}
                onChange={onAdded}
              />
            )}
          </li>
        ))}
      </ul>
    </Window>
  );
}
