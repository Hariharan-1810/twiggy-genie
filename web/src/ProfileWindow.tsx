import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { call, type Profile } from "./api";
import { ProfileFields, readProfile } from "./ProfileFields";

type Props = { profile: Profile; onChange: (profile: Profile) => void; onClose: () => void };

/** Change the profile, or make a key for another AI assistant. */
export function ProfileWindow({ profile, onChange, onClose }: Props) {
  const box = useRef<HTMLDialogElement>(null);
  const [problem, setProblem] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    box.current?.showModal();
  }, []);

  async function save(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    try {
      onChange(await (await call("PUT", "/profile", readProfile(form))).json());
      setSaved(true);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  function startOver() {
    setProblem("");
    setSaved(false);
  }

  return (
    <dialog ref={box} onClose={onClose} aria-label="Your profile">
      <form onSubmit={save} onChange={startOver}>
        <h2>Your profile</h2>
        <p className="small">
          {profile.email}. Only you can change this: Genie and other AI assistants can’t.
        </p>
        <ProfileFields profile={profile} />
        {problem && (
          <p className="problem" role="alert">
            {problem}
          </p>
        )}
        <div className="row">
          <button className="main">Save</button>
          <button type="button" onClick={() => box.current?.close()}>
            Close
          </button>
          {saved && <span role="status">Saved</span>}
        </div>
      </form>
      <AssistantKey />
    </dialog>
  );
}

function AssistantKey() {
  const [key, setKey] = useState("");
  const [problem, setProblem] = useState("");
  const address = `${location.origin}/mcp`;

  async function create() {
    setProblem("");
    try {
      setKey((await (await call("POST", "/mcp-token")).json()).token);
    } catch (error) {
      setProblem((error as Error).message);
    }
  }

  return (
    <section>
      <h2>Order from your own AI assistant</h2>
      <p>
        Claude, Cursor and other assistants can order here too, with the same safety checks. Give
        them this address and a key.
      </p>
      <code>{address}</code>
      {key && (
        <>
          <code>{key}</code>
          <p className="small">
            Copy the key now: it is shown only once. Anyone who has it can order as you.
          </p>
          <p>For Claude Code, run:</p>
          <code>
            claude mcp add --transport http twiggy {address} --header "Authorization: Bearer {key}"
          </code>
        </>
      )}
      {problem && <p className="problem">{problem}</p>}
      <div className="row">
        <button onClick={create}>{key ? "Create another key" : "Create a key"}</button>
        <span className="small">A new key cancels the old one.</span>
      </div>
    </section>
  );
}
