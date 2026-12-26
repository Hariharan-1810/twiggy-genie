import { useState } from "react";
import { Icon } from "./Icon";

const saved = localStorage.getItem("theme");
if (saved) document.documentElement.dataset.theme = saved;

/** Light or dark. It starts with what the device uses, and remembers a change. */
export function ThemeButton() {
  const [isDark, setIsDark] = useState(() => {
    const chosen = document.documentElement.dataset.theme;
    return chosen ? chosen === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  });

  function change() {
    const theme = isDark ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("theme", theme);
    setIsDark(!isDark);
  }

  const label = isDark ? "Light mode" : "Dark mode";
  return (
    <button aria-label={label} title={label} onClick={change}>
      <Icon name={isDark ? "sun" : "moon"} />
    </button>
  );
}
