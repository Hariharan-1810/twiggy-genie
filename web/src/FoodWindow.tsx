import { type SubmitEvent, useState } from "react";
import { call } from "./api";
import { FoodFields, readFood } from "./ProfileFields";
import { Window } from "./Window";

type Props = {
  title: string;
  button: string;
  path: string; // where the answers go
  onDone: (reply: Response) => Promise<void>;
  onClose: () => void;
};

/** The questions our server needs before anyone orders: diet, allergies and city. */
export function FoodWindow({ title, button, path, onDone, onClose }: Props) {
  const [problem, setProblem] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    try {
      await onDone(await call("POST", path, readFood(new FormData(event.currentTarget))));
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  }

  return (
    <Window
      title={title}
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
            {button}
          </button>
        </>
      }
    >
      <p>Our server checks every dish against these answers. No AI can change them.</p>
      <FoodFields />
      <p className="small">
        No email needed. We delete this after about 2 days. A demo, for people aged 18 and over: no real
        food, no money.
      </p>
    </Window>
  );
}
