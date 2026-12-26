import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icon";
import { ThemeButton } from "./ThemeButton";

type Item = { href: string; label: string; icon: IconName; current?: boolean };

type Props = {
  home?: string; // where the logo leads
  items: Item[];
  children: ReactNode;
};

/** The glass bar on top. On a phone its links move to a dock at the bottom. */
export function Bar({ home = "#", items, children }: Props) {
  return (
    <header className="bar">
      <a className="logo glass" href={home} aria-label="Twiggy Genie, home">
        <img src="/icon.svg" alt="" width="28" height="28" />
        Twiggy Genie
      </a>
      <nav className="glass">
        {items.map(({ href, label, icon, current }) => (
          <a key={href} href={href} aria-current={current ? "page" : undefined}>
            <Icon name={icon} />
            <span>{label}</span>
          </a>
        ))}
      </nav>
      <div className="actions glass">
        <ThemeButton />
        {children}
      </div>
    </header>
  );
}
