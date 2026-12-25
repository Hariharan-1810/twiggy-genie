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

/** What Genie needs to know to choose safely. Sign up and the profile page share it. */
export function ProfileFields({ profile }: { profile?: Profile }) {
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
      <div className="pair">
        <label>
          Diet
          <select name="diet" defaultValue={profile?.diet ?? ""} required>
            <option value="" disabled>
              Choose
            </option>
            {Object.entries(DIETS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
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
      </div>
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
      <div className="pair">
        <label>
          City
          <select name="city" defaultValue={profile?.city ?? ""} required>
            <option value="" disabled>
              Choose
            </option>
            {CITIES.map((city) => (
              <option key={city}>{city}</option>
            ))}
          </select>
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

export function readProfile(form: FormData) {
  if (!form.has("allergens")) throw new Error("Choose your allergies, or “No allergies”.");
  return {
    diet: form.get("diet"),
    budget: Number(form.get("budget")),
    allergens: form.getAll("allergens").filter((one) => one !== NONE),
    city: form.get("city"),
    address: form.get("address"),
  };
}
