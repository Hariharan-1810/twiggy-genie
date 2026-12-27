import { useEffect, useState } from "react";
import type { Profile } from "./api";
import { Bar } from "./Bar";
import { ConnectSteps } from "./Connect";
import { FoodWindow } from "./FoodWindow";
import { Home } from "./Home";
import type { IconName } from "./Icon";
import { LogIn } from "./LogIn";
import { Samples } from "./Samples";

const PARTS: [string, string, IconName][] = [
  ["#how", "How it works", "guide"],
  ["#what-if", "What if", "shield"],
  ["#tools", "Tools", "tools"],
  ["#connect", "Connect", "connect"],
  ["#status", "Status", "status"],
];

/** Home for visitors, with the windows that ask what our server needs to know. */
export function Welcome({ onLogIn }: { onLogIn: (profile: Profile, question?: string) => void }) {
  const [craving, setCraving] = useState("");
  const [open, setOpen] = useState<"start" | "key" | "log in">();
  const [token, setToken] = useState<string>();
  const close = () => setOpen(undefined);

  // A link like /#what-if: the browser looked for that part before it was there.
  useEffect(() => {
    document.getElementById(location.hash.slice(1))?.scrollIntoView();
  }, []);

  return (
    <>
      <Bar items={PARTS.map(([href, label, icon]) => ({ href, label, icon }))}>
        <button onClick={() => setOpen("log in")}>Log in</button>
      </Bar>
      <Home
        onSearch={(words) => {
          setCraving(words);
          setOpen("start");
        }}
        start={
          <>
            <p className="or">Or start in one tap with a sample account</p>
            <Samples onLogIn={onLogIn} />
          </>
        }
        connect={
          <>
            <p className="lead">
              It needs our address and a key. The key carries your diet and allergies, and the AI
              can’t change them.
            </p>
            <ConnectSteps
              token={token}
              onMake={() => setOpen("key")}
              note="No login needed. We only ask for your diet, allergies and city. It works for about 2 days."
            />
          </>
        }
      />

      {open === "start" && (
        <FoodWindow
          title="Before Genie looks"
          button="Start ordering"
          path="/guest"
          onDone={async (reply) => onLogIn(await reply.json(), craving)}
          onClose={close}
        />
      )}
      {open === "key" && (
        <FoodWindow
          title="Who is the key for?"
          button="Make the key"
          path="/eval/token"
          onDone={async (reply) => {
            setToken((await reply.json()).token);
            close();
          }}
          onClose={close}
        />
      )}
      {open === "log in" && <LogIn onLogIn={onLogIn} onClose={close} />}
    </>
  );
}
