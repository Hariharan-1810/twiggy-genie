import { type Profile, rupees } from "./api";

const DIETS: Record<string, string> = {
  veg: "Vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
  nonveg: "Eats everything",
};

/** What our server knows about you, and checks every dish against. */
export function Facts({ profile }: { profile: Profile }) {
  const allergies = profile.allergens.map((one) => `no ${one.replace("_", " ")}`);
  const facts = [DIETS[profile.diet], ...allergies, profile.city, `${rupees(profile.budget)} budget`];
  return (
    <ul className="my-facts">
      {facts.map((fact) => (
        <li key={fact}>{fact}</li>
      ))}
    </ul>
  );
}
