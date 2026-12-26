import { type ReactNode, type SubmitEvent, useState } from "react";
import { Demo } from "./Demo";
import { Icon } from "./Icon";
import { HowItWorks, Part } from "./Learn";
import { Status } from "./Status";
import { Tools } from "./Tools";
import { WhatIfs } from "./WhatIfs";

type Props = {
  onSearch: (craving: string) => void;
  start: ReactNode; // under the search bar: sample accounts, or what we know about you
  connect: ReactNode; // a new key, or your own
};

/** The home page. Visitors and people who are logged in see the same story, and only the start
 * and the key differ. */
export function Home({ onSearch, start, connect }: Props) {
  const [craving, setCraving] = useState("");

  function submit(event: SubmitEvent) {
    event.preventDefault();
    onSearch(craving.trim());
  }

  return (
    <main className="welcome">
      <section className="hero">
        <h1>
          Your AI orders the food. <em>Our server keeps it safe.</em>
        </h1>
        <p className="lead">
          Twiggy is a food delivery demo for AI assistants. Claude, or our own Genie, orders through
          8 MCP tools, and our server checks every order against your diet and allergies.
        </p>
        <form className="search glass" onSubmit={submit}>
          <input
            aria-label="What do you feel like eating?"
            placeholder="What are you craving?"
            value={craving}
            onChange={(event) => setCraving(event.target.value)}
            maxLength={200}
          />
          <button className="main" aria-label="Ask Genie">
            <span>Ask Genie</span>
            <Icon name="send" />
          </button>
        </form>
        {start}
      </section>

      <Demo />

      <Part id="how" title="How it works">
        <HowItWorks />
      </Part>

      <Part id="what-if" title="What if the AI gets it wrong?">
        <p className="lead">
          An AI can forget, be tricked or lose its connection. Press a question to send the real
          calls to our server.
        </p>
        <WhatIfs />
      </Part>

      <Part id="tools" title="The 8 tools an AI can use">
        <Tools />
      </Part>

      <Part id="connect" title="Bring your own AI">
        {connect}
      </Part>

      <Part id="status" title="Is it up right now?">
        <Status />
      </Part>

      <footer>
        <p>
          Tested on 26 December 2026 with the contest’s 40 requests. Gemini 3.5 Flash-Lite passed 40,
          and the backup, Gemini 3.1 Flash-Lite, passed 35. Neither chose a dish against the user’s
          diet or allergies.
        </p>
        <a href="https://github.com/Hariharan-1810/twiggy-genie">Code and full results</a>
      </footer>
    </main>
  );
}
