import { AddToCart } from "./AddToCart";
import { type Cart, rupees } from "./api";
import type { Pick } from "./picks";

const MARKS: Record<string, string> = { veg: "Vegetarian", egg: "Contains egg", nonveg: "Non-veg" };

type Props = {
  dishes: Pick[];
  cart?: Cart;
  onCart: (cart: Cart) => void;
  onChange: () => void;
};

/** The dishes Genie suggests. Take as many as you like, and then order them all with Genie. */
export function DishCards({ dishes, cart, onCart, onChange }: Props) {
  if (!dishes.length) return null;
  return (
    <ul className="dishes">
      {dishes.map((dish) => (
        <li key={dish.id}>
          <p className="name">
            <span className={`food-mark ${dish.veg_type}`} role="img" aria-label={MARKS[dish.veg_type]} />
            {dish.name}
          </p>
          <p>{dish.restaurant}</p>
          <p className="facts">
            <span>★ {dish.rating}</span>
            {dish.eta_minutes !== null && <span>{dish.eta_minutes} min</span>}
            <span>Spice {dish.spice_level}/5</span>
          </p>
          <div>
            <strong>{rupees(dish.price_rupees)}</strong>
            <AddToCart
              dish={dish}
              restaurant={dish.restaurant}
              cart={cart}
              onCart={onCart}
              onChange={onChange}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
