import { useEffect, useState } from "react";

/** The page named after the # in the address, so the browser's back button works. */
export function useView<Name extends string>(names: readonly Name[], first: Name): Name {
  const read = () => names.find((name) => `#${name}` === location.hash) ?? first;
  const [view, setView] = useState(read);

  useEffect(() => {
    function move() {
      // No fade between the pages: the browser's own one crashed Safari's engine in our tests.
      setView(read());
      scrollTo(0, 0);
    }
    addEventListener("hashchange", move);
    return () => removeEventListener("hashchange", move);
  }, []);

  return view;
}
