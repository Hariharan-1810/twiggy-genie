import { type SubmitEvent, useState } from "react";
import { call, type Profile } from "./api";
import { PasswordWindow } from "./PasswordWindow";
import { ProfileFields, readProfile } from "./ProfileFields";
import { Window } from "./Window";

type Props = { profile: Profile; onChange: (profile: Profile) => void; onClose: () => void };

/** Change what our server checks. Only a person can do this, never an AI. */
export function ProfileWindow({ profile, onChange, onClose }: Props) {
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);
  const [hasChanges, setHasChanges] = useState(false);
  const [showPassword, setShowPassword] = useState(false);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    startOver();
    try {
      onChange(await (await call("PUT", "/profile", readProfile(form))).json());
      setSaved(true);
      setHasChanges(false);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  function startOver() {
    setProblem("");
    setSaved(false);
  }

  return (
    <>
      <Window
        title="Your profile"
        onClose={onClose}
        onSubmit={save}
        hasChanges={hasChanges}
        onChange={() => {
          startOver();
          setHasChanges(true);
        }}
        footer={
          <>
            {problem && (
              <p className="problem" role="alert">
                {problem}
              </p>
            )}
            {saved && <p role="status">Saved. Our server uses it from now on.</p>}
            <button className="main">Save</button>
          </>
        }
      >
        <p className="small">
          {profile.email ?? "You are a guest, for about 2 days"}. Only you can change this: Genie and other
          AI assistants can’t.
        </p>
        <ProfileFields profile={profile} />
        {profile.email && (
          <div className="row">
            <button type="button" onClick={() => setShowPassword(true)}>
              Change password
            </button>
          </div>
        )}
      </Window>
      {/* Beside the form, because React passes a submit on to every form around it. */}
      {showPassword && <PasswordWindow onClose={() => setShowPassword(false)} />}
    </>
  );
}
