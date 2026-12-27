import { useEffect, useRef, useState } from "react";
import { call, type Profile } from "./api";
import { ConnectSteps } from "./Connect";

const when = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

type Props = {
  profile: Profile;
  token?: string; // the key, if it was made since the page was opened
  onToken: (token: string) => void;
};

/** The key of someone who is logged in. An older key can't be shown: we only store its hash. */
export function MyKey({ profile, token, onToken }: Props) {
  const [madeAt, setMadeAt] = useState<string | null>(null);
  const [problem, setProblem] = useState("");
  const busy = useRef(false);

  useEffect(() => {
    call("GET", "/mcp-token")
      .then((reply) => reply.json())
      .then((about) => setMadeAt(about.made_at))
      .catch((error: Error) => setProblem(error.message));
  }, []);

  async function make() {
    if (busy.current) return; // a second key at the same moment would cancel the first
    busy.current = true;
    setProblem("");
    try {
      onToken((await (await call("POST", "/mcp-token")).json()).token);
    } catch (error) {
      setProblem((error as Error).message);
    }
    busy.current = false;
  }

  const lasts = profile.email ? "It works until you make a new one." : "As a guest, for about 2 days.";
  const old = madeAt && !token ? `You have a key, made on ${when.format(new Date(madeAt))}.` : "";
  return (
    <ConnectSteps
      token={token}
      hasOldKey={Boolean(old)}
      onMake={make}
      note={
        old
          ? `${old} We can’t show it again, because we only store a scrambled copy. A new key replaces it.`
          : lasts
      }
      problem={problem}
    />
  );
}
