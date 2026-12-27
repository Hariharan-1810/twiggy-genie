import { type SubmitEvent, useState } from "react";
import { call } from "./api";
import { Window } from "./Window";

/** Change the password. Our server then logs out every other device. */
export function PasswordWindow({ onClose }: { onClose: () => void }) {
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setProblem("");
    try {
      await call("PUT", "/password", { old: form.get("old"), new: form.get("new") });
      setSaved(true);
    } catch (error) {
      setProblem((error as Error).message);
    }
    setBusy(false);
  }

  return (
    <Window
      title="Change your password"
      onClose={onClose}
      onSubmit={save}
      footer={
        <>
          {problem && (
            <p className="problem" role="alert">
              {problem}
            </p>
          )}
          {saved && <p role="status">Changed. Every other device is logged out.</p>}
          {!saved && (
            <button className="main" disabled={busy}>
              Change password
            </button>
          )}
        </>
      }
    >
      <p>
        This also logs out your other devices and cancels the key for your own AI. You can make a
        new key on the Connect page.
      </p>
      <label>
        Old password
        <input name="old" type="password" autoComplete="current-password" maxLength={128} required />
      </label>
      <label>
        New password
        <input
          name="new"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={128}
          required
        />
        <small>At least 8 characters</small>
      </label>
    </Window>
  );
}
