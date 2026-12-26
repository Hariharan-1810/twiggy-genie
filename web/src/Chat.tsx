import { type SubmitEvent, useEffect, useRef, useState } from "react";
import { type ApiError, call, type Profile } from "./api";
import { addEvent, type ChatEvent, type Line, needsYes, readEvents } from "./events";
import { ProfileWindow } from "./ProfileWindow";
import { Side } from "./Side";
import { ToolStep } from "./ToolStep";
import { Words } from "./Words";

const IDEAS = [
  "Something spicy under ₹300",
  "Order me a masala dosa",
  "Mujhe kuch meetha khana hai",
];

type Props = { profile: Profile; onChange: (profile: Profile) => void; onLogOut: () => void };

export function Chat({ profile, onChange, onLogOut }: Props) {
  const [lines, setLines] = useState<Line[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true); // until the earlier chat is here
  const [showProfile, setShowProfile] = useState(false);
  const [toolsUsed, setToolsUsed] = useState(0);
  const latestTurn = useRef(0); // the last turn on this screen, so an old screen can't say yes
  const end = useRef<HTMLDivElement>(null);

  const add = (event: ChatEvent) => setLines((before) => addEvent(before, event));

  function explain(error: ApiError) {
    if (error.status === 401) onLogOut();
    else add({ kind: "error", data: error.message });
  }

  async function loadChat() {
    const chat = await (await call("GET", "/chat")).json();
    latestTurn.current = chat.latest_turn;
    setLines(chat.lines);
  }

  useEffect(() => {
    loadChat()
      .catch(explain)
      .finally(() => setBusy(false));
  }, []);

  useEffect(() => {
    // In braces, because Chrome returns a promise here and React would try to call it.
    end.current?.scrollIntoView({ block: "end" });
  }, [lines, busy]);

  async function send(text: string) {
    setLines((before) => [...before, { kind: "user", text }]);
    setMessage("");
    setBusy(true);
    try {
      const reply = await call("POST", "/chat", {
        message: text,
        latest_turn: latestTurn.current,
      });
      let finished = false;
      for await (const event of readEvents(reply.body!)) {
        if (event.kind === "moved_on") {
          await loadChat();
          add({ kind: "error", data: event.data });
        } else add(event);
        // Both can mean a new cart, so look at it again.
        if (["tool_finished", "moved_on"].includes(event.kind)) setToolsUsed((before) => before + 1);
        if (event.kind === "done") {
          latestTurn.current = event.data.latest_turn ?? latestTurn.current;
          finished = true;
        }
      }
      if (!finished) throw new Error("cut off");
    } catch (error) {
      if (error instanceof Error && "status" in error) explain(error as ApiError);
      else {
        const lost = "The connection was lost. Genie finishes on its own: wait a minute, then reload.";
        add({ kind: "error", data: lost });
      }
    } finally {
      setBusy(false);
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (message.trim() && !busy) send(message.trim());
  }

  async function startAgain() {
    await call("DELETE", "/chat").then(loadChat).catch(explain);
  }

  async function logOut() {
    await call("POST", "/logout").then(onLogOut, explain);
  }

  const waiting = busy ? undefined : needsYes(lines);

  return (
    <div className="chat">
      <header>
        <strong>Twiggy Genie</strong>
        <button onClick={() => setShowProfile(true)}>Profile</button>
        <button onClick={startAgain} disabled={busy || !lines.length}>
          New chat
        </button>
        <button onClick={logOut}>Log out</button>
      </header>
      {showProfile && (
        <ProfileWindow
          profile={profile}
          onChange={onChange}
          onClose={() => setShowProfile(false)}
        />
      )}
      <Side toolsUsed={toolsUsed} profile={profile} />
      <main aria-live="polite">
        {!lines.length && (
          <section className="hello">
            <h1>What do you feel like eating?</h1>
            <p>
              Genie knows your diet, allergies, budget and address in {profile.city}. Just say what
              you want.
            </p>
            {IDEAS.map((idea) => (
              <button key={idea} onClick={() => send(idea)} disabled={busy}>
                {idea}
              </button>
            ))}
          </section>
        )}
        {lines.map((line, index) =>
          line.kind === "tool" ? (
            <ToolStep key={index} line={line} />
          ) : (
            <p key={index} className={line.kind}>
              {line.kind === "genie" ? <Words text={line.text} /> : line.text}
            </p>
          ),
        )}
        {busy && lines.length > 0 && <p className="thinking">Genie is on it…</p>}
        {waiting && (
          <button className="main yes" onClick={() => send("Yes")}>
            {waiting.text === "place_order" ? "Yes, order it anyway" : "Yes, place this order"}
          </button>
        )}
        <div ref={end} />
      </main>
      <form onSubmit={submit}>
        <input
          aria-label="Message to Genie"
          placeholder="Type in English or Hinglish"
          value={message}
          maxLength={1000}
          onChange={(event) => setMessage(event.target.value)}
        />
        <button className="main" disabled={busy || !message.trim()}>
          Send
        </button>
        <p className="small">
          Demo: no real food or money. Chats go to Google’s Gemini, and people there may read them,
          so don’t share private details.
        </p>
      </form>
    </div>
  );
}
