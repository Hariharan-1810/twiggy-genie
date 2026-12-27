import type { ComponentProps } from "react";
import { MyKey } from "./MyKey";

/** Connect your own AI. It orders as you, with your diet and allergies. */
export function ConnectPage(props: ComponentProps<typeof MyKey>) {
  return (
    <main className="page">
      <h1>Connect your own AI</h1>
      <p>
        Claude and other assistants can order here as you, with the same cart and the same safety
        checks as Genie. Your cart and orders on the Genie page follow within seconds.
      </p>
      <h2 className="hidden">Three steps</h2>
      <MyKey {...props} />
    </main>
  );
}
