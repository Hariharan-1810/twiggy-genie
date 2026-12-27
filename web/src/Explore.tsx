import { type SubmitEvent, useEffect, useState } from "react";
import { call, type Profile, rupees } from "./api";
import { MenuWindow } from "./MenuWindow";
import type { Basket } from "./useBasket";

const CUISINES = [
  "South Indian",
  "North Indian",
  "Biryani",
  "Chinese",
  "Street Food",
  "Healthy",
  "Seafood",
  "Desserts",
];

type Restaurant = {
  id: string;
  name: string;
  cuisine: string;
  rating: number;
  accepting_orders: boolean;
  matching_dishes: number;
  dishes: { id: string; name: string; price_rupees: number; eta_minutes: number | null }[];
};
type Found = { restaurants: Restaurant[]; total_restaurants: number; hidden_dishes: number };

/** Look around without the AI. The same search as the MCP tool, so the same rules. */
export function Explore({ profile, basket, onAdded }: { profile: Profile; basket: Basket; onAdded: () => void }) {
  const [cuisine, setCuisine] = useState("");
  const [words, setWords] = useState({ query: "", max_price: "" });
  const [found, setFound] = useState<Found>();
  const [problem, setProblem] = useState("");
  const [open, setOpen] = useState<string>();

  useEffect(() => {
    let isOld = false;
    const filters = Object.entries({ ...words, cuisine }).filter(([, value]) => value);
    setProblem("");
    call("GET", `/restaurants?${new URLSearchParams(filters)}`)
      .then((reply) => reply.json())
      .then((answer) => isOld || setFound(answer))
      .catch((error: Error) => isOld || setProblem(error.message));
    return () => {
      isOld = true; // a newer search has started
    };
  }, [cuisine, words, profile]);

  function search(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setWords({ query: String(form.get("query")), max_price: String(form.get("max_price")) });
  }

  return (
    <main className="page">
      <h1>Explore {profile.city}</h1>
      <p>
        Only dishes that fit your profile are listed.
        {found && found.hidden_dishes > 0 && ` ${found.hidden_dishes} unsafe ones are hidden.`}
      </p>
      <form className="filters glass" onSubmit={search}>
        <input name="query" aria-label="Dish" placeholder="Search a dish" maxLength={100} />
        <input
          name="max_price"
          aria-label="Highest price"
          placeholder="Up to ₹"
          type="number"
          min={1}
          max={1000000}
        />
        <button className="main">Search</button>
      </form>
      <div className="cuisines">
        {["", ...CUISINES].map((one) => (
          <button key={one} aria-pressed={cuisine === one} onClick={() => setCuisine(one)}>
            {one || "All"}
          </button>
        ))}
      </div>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      {!found && !problem && <p className="empty">Looking…</p>}
      {found && !found.restaurants.length && (
        <p className="empty">Nothing safe matches this. Try another dish or a higher price.</p>
      )}
      <ul className="places">
        {found?.restaurants.map((place) => (
          <li key={place.id}>
            <button className="glass" onClick={() => setOpen(place.id)}>
              <span className="top">
                <span className="small">{place.cuisine}</span>
                <span>★ {place.rating}</span>
              </span>
              <strong>{place.name}</strong>
              <span className="small">
                {place.accepting_orders
                  ? `from ${Math.min(...place.dishes.map((dish) => dish.eta_minutes ?? Infinity))} min, open`
                  : "Closed, no orders now"}
              </span>
              <span className="few">
                {place.dishes.slice(0, 3).map((dish) => (
                  <span key={dish.id}>
                    <span>{dish.name}</span>
                    <span>{rupees(dish.price_rupees)}</span>
                  </span>
                ))}
              </span>
              <span className="more">
                See the full menu
              </span>
            </button>
          </li>
        ))}
      </ul>
      {found && found.total_restaurants > found.restaurants.length && (
        <p className="empty">
          The best {found.restaurants.length} of {found.total_restaurants}. Search a dish to narrow
          it down.
        </p>
      )}
      {open && (
        <MenuWindow
          restaurantId={open}
          basket={basket}
          onAdded={onAdded}
          onClose={() => setOpen(undefined)}
        />
      )}
    </main>
  );
}
