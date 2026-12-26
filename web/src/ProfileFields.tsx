import { useState } from "react";
import type { Profile } from "./api";

const DIETS = { veg: "Vegetarian", jain: "Jain", eggetarian: "Eggetarian", nonveg: "Non-veg" };
const CITIES = ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"];
const ALLERGENS = {
  peanut: "Peanut",
  tree_nut: "Tree nuts (cashew, almond…)",
  dairy: "Dairy",
  egg: "Egg",
  gluten: "Gluten",
  shellfish: "Shellfish",
  soy: "Soy",
};
const NONE = "none";

/** What our server needs to keep a person safe. The first page asks only this. */
export function FoodFields({ profile }: { profile?: Profile }) {
  // Nothing is chosen at first: "not answered" must never be read as "no allergies".
  const [allergens, setAllergens] = useState(
    profile ? (profile.allergens.length ? profile.allergens : [NONE]) : [],
  );

  function toggle(name: string) {
    if (allergens.includes(name)) setAllergens(allergens.filter((one) => one !== name));
    else if (name === NONE) setAllergens([NONE]);
    else setAllergens([...allergens.filter((one) => one !== NONE), name]);
  }

  return (
    <>
      <fieldset>
        <legend>Your diet</legend>
        {Object.entries(DIETS).map(([value, label]) => (
          <label key={value} className="chip">
            <input
              type="radio"
              name="diet"
              value={value}
              defaultChecked={profile?.diet === value}
              required
            />
            <span className={`food-mark ${value === "eggetarian" ? "egg" : value}`} />
            {label}
          </label>
        ))}
      </fieldset>
      <fieldset>
        <legend>Allergies</legend>
        {Object.entries({ [NONE]: "No allergies", ...ALLERGENS }).map(([value, label]) => (
          <label key={value} className="chip">
            <input
              type="checkbox"
              name="allergens"
              value={value}
              checked={allergens.includes(value)}
              onChange={() => toggle(value)}
            />
            {label}
          </label>
        ))}
        {allergens.includes("peanut") && !allergens.includes("tree_nut") && (
          <small>Cashews and almonds count as tree nuts. Add them too if you avoid those.</small>
        )}
      </fieldset>
      <label>
        City
        <select name="city" defaultValue={profile?.city ?? "Bengaluru"}>
          {CITIES.map((city) => (
            <option key={city}>{city}</option>
          ))}
        </select>
      </label>
    </>
  );
}

/** Everything in a profile. Sign up and the profile page share it. */
export function ProfileFields({ profile }: { profile?: Profile }) {
  return (
    <>
      <FoodFields profile={profile} />
      <div className="pair">
        <label>
          Usual budget (₹)
          <input
            name="budget"
            type="number"
            min={1}
            max={1000000}
            defaultValue={profile?.budget ?? 500}
            required
          />
        </label>
        <label>
          Delivery address
          <input
            name="address"
            maxLength={300}
            autoComplete="off"
            placeholder="12 MG Road"
            defaultValue={profile?.address}
            required
          />
        </label>
      </div>
    </>
  );
}

export function readFood(form: FormData) {
  if (!form.has("allergens")) throw new Error("Choose your allergies, or “No allergies”.");
  return {
    diet: form.get("diet"),
    allergens: form.getAll("allergens").filter((one) => one !== NONE),
    city: form.get("city"),
  };
}

export function readProfile(form: FormData) {
  return {
    ...readFood(form),
    budget: Number(form.get("budget")),
    address: form.get("address"),
  };
}
