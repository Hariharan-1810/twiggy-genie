import { useState } from "react";

const ADDRESS = `${location.origin}/mcp`;
const NO_KEY = "<your key>"; // stands in the command until there is a real one
const WAYS = ["Claude Code", "Claude app", "Another app"] as const;

type Props = {
  token?: string; // missing until there is a key that we can show
  hasOldKey?: boolean; // there is one, but it was only shown when it was made
  onMake: () => void;
  note: string; // how long the key works
  problem?: string;
};

/** Connect another AI in three steps. The key goes into the command by itself. */
export function ConnectSteps({ token, hasOldKey, onMake, note, problem }: Props) {
  return (
    <div className="own-key glass">
      <h3>1. {token || hasOldKey ? "Your key" : "Make a key"}</h3>
      {token && <Copy text={token} />}
      <div className="row">
        <button className={token ? "" : "main"} onClick={onMake}>
          {token || hasOldKey ? "Make a new key" : "Make a key"}
        </button>
        <span className="small">
          {token ? "Copy it now. Anyone who has it can order as you. A new key replaces it." : note}
        </span>
      </div>
      {problem && (
        <p className="problem" role="alert">
          {problem}
        </p>
      )}
      <h3>2. Give it to your AI</h3>
      <p className={token ? "note" : "small"} role="status">
        {token
          ? "Your key is already filled in below."
          : hasOldKey
            ? "Put your key where it says <your key>, or make a new one, and it is filled in here."
            : "Make the key first. It is then filled in here, ready to copy."}
      </p>
      <Ways token={token ?? NO_KEY} canCopy={Boolean(token) || Boolean(hasOldKey)} />
      <h3>3. Ask for food</h3>
      <p>Try “Order me something spicy under ₹300”.</p>
    </div>
  );
}

/** Without any key there is nothing useful to copy yet. */
function Ways({ token, canCopy }: { token: string; canCopy: boolean }) {
  const [way, setWay] = useState<(typeof WAYS)[number]>("Claude Code");
  return (
    <div className="connect">
      <div className="tabs">
        {WAYS.map((one) => (
          <button key={one} type="button" aria-pressed={way === one} onClick={() => setWay(one)}>
            {one}
          </button>
        ))}
      </div>
      {way === "Claude Code" && (
        <>
          <p>Run this in your terminal.</p>
          <Copy
            text={`claude mcp add --transport http twiggy ${ADDRESS} --header "Authorization: Bearer ${token}"`}
            canCopy={canCopy}
          />
        </>
      )}
      {way === "Claude app" && (
        <>
          <p>
            Add a custom connector with this address. Choose “API key” as the sign-in method, and
            paste the key.
          </p>
          <Copy text={ADDRESS} />
          <Copy text={token} canCopy={canCopy && token !== NO_KEY} />
        </>
      )}
      {way === "Another app" && (
        <>
          <p>Any app that can use a remote MCP server (Streamable HTTP) needs these two lines.</p>
          <Copy text={ADDRESS} />
          <Copy text={`Authorization: Bearer ${token}`} canCopy={canCopy} />
        </>
      )}
    </div>
  );
}

function Copy({ text, canCopy = true }: { text: string; canCopy?: boolean }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    await navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="copy">
      <code>{text}</code>
      {canCopy && (
        <button type="button" onClick={copy}>
          {copied ? "Copied" : "Copy"}
        </button>
      )}
    </div>
  );
}
