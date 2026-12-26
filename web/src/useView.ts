import { useEffect, useState } from "react";
import { flushSync } from "react-dom";

/** The page named after the # in the address, so the browser's back button works. */
export function useView<Name extends string>(names: readonly Name[], first: Name): Name {
  const read = () => names.find((name) => `#${name}` === location.hash) ?? first;
  const [view, setView] = useState(read);

  useEffect(() => {
    function move() {
      const next = read();
      // Fades from the old page to the new one, where the browser knows how.
      if (document.startViewTransition) {
        document.startViewTransition(() => flushSync(() => setView(next)));
      } else setView(next);
      scrollTo(0, 0);
    }
    addEventListener("hashchange", move);
    return () => removeEventListener("hashchange", move);
  }, []);

  return view;
}
