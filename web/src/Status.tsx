import { useEffect, useState } from "react";
import { type Check, checkEverything } from "./checks";

/** Is everything up? Checked live from your browser. */
export function Status() {
  const [checks, setChecks] = useState<Check[]>();
  const [busy, setBusy] = useState(true);

  async function look() {
    setBusy(true);
    setChecks(await checkEverything());
    setBusy(false);
  }

  useEffect(() => {
    look();
  }, []);

  const down = checks?.filter((one) => !one.ok) ?? [];
  const verdict = !checks
    ? "Checking…"
    : down.length
      ? `Not working: ${down.map((one) => one.name).join(", ")}`
      : "Everything is working";
  return (
    <div className="status glass">
      <header>
        <span className={`light ${!checks ? "" : down.length ? "bad" : "good"}`} />
        <strong role="status">{verdict}</strong>
        <button onClick={look} disabled={busy}>
          Check again
        </button>
      </header>
      <ul>
        {checks?.map(({ name, ok, detail }) => (
          <li key={name}>
            <span className={`light ${ok ? "good" : "bad"}`} />
            <strong>{name}</strong>
            <span className="small">{detail}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
