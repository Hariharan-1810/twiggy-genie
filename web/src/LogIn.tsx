import { type SubmitEvent, useState } from "react";
import { call, type Profile } from "./api";
import { ProfileFields, readProfile } from "./ProfileFields";
import { Window } from "./Window";

type Props = { onLogIn: (profile: Profile) => void; onClose: () => void };

/** Log in, or create an account that isn't deleted after 2 days. */
export function LogIn({ onLogIn, onClose }: Props) {
  const [isNew, setIsNew] = useState(false);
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
    <Window
      title={isNew ? "Create an account" : "Log in"}
      onClose={onClose}
      onSubmit={submit}
      onChange={() => setProblem("")}
      footer={
        <>
          {problem && (
            <p className="problem" role="alert">
              {problem}
            </p>
          )}
          <button className="main" disabled={busy}>
            {isNew ? "Create account" : "Log in"}
          </button>
        </>
      }
    >
      <div className="tabs">
        <button type="button" aria-pressed={!isNew} onClick={() => (setIsNew(false), setProblem(""))}>
          Log in
        </button>
        <button type="button" aria-pressed={isNew} onClick={() => (setIsNew(true), setProblem(""))}>
          Create account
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
      {isNew && (
        <p className="small">
          This is a demo, so you don’t need to use your real address. For people aged 18 and over.
        </p>
      )}
    </Window>
  );
}
