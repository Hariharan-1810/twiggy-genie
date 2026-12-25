import { type SubmitEvent, useState } from "react";
import { call, type Profile } from "./api";
import { ProfileFields, readProfile } from "./ProfileFields";

/** Log in, or create an account. */
export function Welcome({ onLogIn }: { onLogIn: (profile: Profile) => void }) {
  const [isNew, setIsNew] = useState(true);
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const who = { email: form.get("email"), password: form.get("password") };
    setBusy(true);
    try {
      const reply = isNew
        ? await call("POST", "/signup", { ...who, ...readProfile(form) })
        : await call("POST", "/login", who);
      onLogIn(await reply.json());
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="welcome">
      <h1>Twiggy Genie</h1>
      <p className="lead">
        Tell Genie what you feel like eating. It finds a dish that fits your diet, allergies and
        budget, and orders only when you say yes.
      </p>
      <form onSubmit={submit} onChange={() => setProblem("")}>
        <div className="tabs">
          <button type="button" aria-pressed={isNew} onClick={() => setIsNew(true)}>
            Create account
          </button>
          <button type="button" aria-pressed={!isNew} onClick={() => setIsNew(false)}>
            Log in
          </button>
        </div>
        <label>
          Email
          <input name="email" type="email" autoComplete="email" required />
        </label>
        <label>
          Password
          <input
            name="password"
            type="password"
            autoComplete={isNew ? "new-password" : "current-password"}
            minLength={isNew ? 8 : undefined}
            maxLength={128}
            required
          />
          {isNew && <small>At least 8 characters</small>}
        </label>
        {isNew && <ProfileFields />}
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
        <button className="main" disabled={busy}>
          {isNew ? "Create account" : "Log in"}
        </button>
        <p className="small">
          This is a demo: no real food is sent and no money is taken.
          {isNew && " You don’t need to use your real address. For people aged 18 and over."}
        </p>
      </form>
    </main>
  );
}
