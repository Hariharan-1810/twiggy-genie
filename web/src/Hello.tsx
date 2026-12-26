import { useEffect, useState } from "react";
import { call, type Profile } from "./api";
import { Facts } from "./Facts";
import { buttons, type Ideas } from "./ideas";

type Props = { profile: Profile; onAsk?: (text: string) => void };

/** An empty chat: what our server already knows, and a few ways to start. */
export function Hello({ profile, onAsk }: Props) {
  const [found, setFound] = useState<Ideas>();

  useEffect(() => {
    // Only an extra. Without it, the other ideas are still there.
    call("GET", "/ideas")
      .then((reply) => reply.json())
      .then(setFound)
      .catch(() => {});
  }, [profile]);

  return (
    <div className="hello">
      <h2>What do you feel like eating?</h2>
      <p>
        {found?.weather && (
          <>
            {/* The licence of the weather data asks for this link next to it. */}
            {found.weather.degrees}° and {found.weather.sky} in {profile.city} (
            <a href="https://open-meteo.com/">weather data by Open-Meteo.com</a>).{" "}
          </>
        )}
        We check every dish against this:
      </p>
      <Facts profile={profile} />
      <div className="ideas">
        {buttons(profile.allergens, found).map(({ label, text, isNow }) => (
          <button
            key={label}
            className={isNow ? "now" : ""}
            disabled={!onAsk}
            onClick={() => onAsk?.(text)}
          >
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
