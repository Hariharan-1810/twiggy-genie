import { Fragment, type SubmitEvent, useEffect, useRef, useState } from "react";
import { type ApiError, call, type Profile } from "./api";
import { Basket } from "./Basket";
import { isSameCart } from "./cards";
import { DishCards } from "./DishCards";
import { addEvent, askedAbout, type ChatEvent, type Line, needsYes, readEvents } from "./events";
import { Hello } from "./Hello";
import { Icon } from "./Icon";
import { McpPanel } from "./McpPanel";
import { picks } from "./picks";
import { ToolStep } from "./ToolStep";
import { useBasket } from "./useBasket";
import { useVoice } from "./useVoice";
import { canListen } from "./voice";
import { Words } from "./Words";

type Props = {
  hidden: boolean;
  profile: Profile;
  question: string; // from another page. Genie answers it as soon as it can
  onAsked: () => void;
  onLogOut: () => void;
  edits: number; // goes up when the user changes the cart or the profile, on any page
  onEdit: () => void;
};

/** The Genie page: MCP calls and the cart on the left, and the chat on the right. */
export function Chat({ hidden, profile, question, onAsked, onLogOut, edits, onEdit }: Props) {
  const [lines, setLines] = useState<Line[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true); // until the earlier chat is here
  const [toolsUsed, setToolsUsed] = useState(0);
  const { cart, setCart, orders } = useBasket(edits + toolsUsed);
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
    if (!question || busy) return;
    onAsked();
    send(question);
  }, [question, busy]);

  const voice = useVoice({ onWords: setMessage, onSpoken: (words) => send(words) });
  const isTalking = voice.state !== "off";

  // On another page nobody expects an open microphone.
  useEffect(() => {
    if (hidden) voice.talk.stop();
  }, [hidden]);

  async function send(text: string) {
    voice.talk.wait();
    let answer = "";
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
        if (["words", "error", "moved_on"].includes(event.kind)) answer += event.data;
        // Both can mean a new cart, so look at it again.
        if (["tool_finished", "moved_on"].includes(event.kind)) setToolsUsed((before) => before + 1);
        if (event.kind === "done") {
          latestTurn.current = event.data.latest_turn ?? latestTurn.current;
          finished = true;
        }
      }
      if (!finished) throw new Error("cut off");
    } catch (error) {
      if (error instanceof Error && "status" in error) {
        explain(error as ApiError);
        answer = error.message;
      } else {
        const lost = "The connection was lost. Genie finishes on its own: wait a minute, then reload.";
        add({ kind: "error", data: lost });
        answer = lost;
      }
    } finally {
      setBusy(false);
      voice.talk.answer(answer); // aloud, but only in a spoken conversation
    }
  }

  function submit(event: SubmitEvent) {
    event.preventDefault();
    if (message.trim() && !busy) send(message.trim());
  }

  async function startAgain() {
    await call("DELETE", "/chat").then(loadChat).catch(explain);
  }

  const ask = busy ? undefined : send;
  // If the cart changed after the question, a yes can't work any more, so don't offer it.
  const waiting =
    !busy && cart && isSameCart(cart, askedAbout(lines)) ? needsYes(lines) : undefined;
  const yes = waiting?.text === "place_order" ? "Yes, order it anyway" : "Yes, place this order";
  useEffect(() => {
    // An empty chat stays at its top. In braces, because Chrome returns a promise here and React
    // would try to call it.
    if (lines.length) end.current?.scrollIntoView({ block: "end" });
  }, [lines, busy, hidden, Boolean(waiting)]);

  return (
    <main className="genie-page" hidden={hidden}>
      <div className="left">
        <McpPanel calls={lines.filter((line) => line.kind === "tool")} />
        <Basket
          cart={cart}
          orders={orders}
          onCart={setCart}
          onChange={onEdit}
          order={
            busy
              ? { label: "Genie is working…" }
              : waiting
                ? { label: yes, go: () => send("Yes") }
                : { label: "Order with Genie", go: () => send("Please order what is in my cart") }
          }
        />
      </div>
      <section className="chat panel glass" aria-label="Chat with Genie">
        <header>
          <h1>Genie</h1>
          <span className={isTalking ? "small talking" : "small"} role="status">
            {busy
              ? "Working on it…"
              : {
                  off: "Orders only after your yes",
                  listening: "Listening…",
                  thinking: "Working on it…",
                  speaking: "Speaking, talk to interrupt",
                }[voice.state]}</span>
          <button onClick={startAgain} disabled={busy || !lines.length}>
            <Icon name="plus" />
            New chat
          </button>
        </header>
        <div className="scroll" aria-live="polite">
          {!lines.length && <Hello profile={profile} onAsk={ask} />}
          {lines.map((line, index) =>
            line.kind === "tool" ? (
              <ToolStep key={index} line={line} />
            ) : (
              <Fragment key={index}>
                <p className={line.kind}>
                  {line.kind === "genie" ? <Words text={line.text} /> : line.text}
                </p>
                {line.kind === "genie" && (
                  <DishCards
                    dishes={picks(lines, index)}
                    cart={cart}
                    onCart={setCart}
                    onChange={onEdit}
                  />
                )}
              </Fragment>
            ),
          )}
          {busy && lines.length > 0 && (
            <p className="thinking" role="status" aria-label="Genie is working">
              <i />
              <i />
              <i />
            </p>
          )}
          {waiting && (
            <button className="main yes" onClick={() => send("Yes")}>
              {yes}
            </button>
          )}
          <div ref={end} />
        </div>
        <form onSubmit={submit}>
          {voice.problem && (
            <p className="problem" role="alert">
              {voice.problem}
            </p>
          )}
          <input
            aria-label="Message to Genie"
            placeholder={isTalking ? "Just talk. English, Hindi or Hinglish" : "Type in English or Hinglish"}
            readOnly={isTalking}
            value={message}
            maxLength={1000}
            onChange={(event) => setMessage(event.target.value)}
          />
          {canListen() && (
            <button
              type="button"
              className={`mic ${voice.state}`}
              aria-label={isTalking ? "End the conversation" : "Talk to Genie"}
              aria-pressed={isTalking}
              disabled={busy && !isTalking}
              onClick={voice.press}
            >
              <Icon name={isTalking ? "stop" : "mic"} />
            </button>
          )}
          <button
            className="main"
            aria-label="Send"
            disabled={busy || isTalking || !message.trim()}
          >
            <Icon name="send" />
          </button>
          <p className="small">
            Demo: no real food or money. Google may read chats
            {canListen() && ", and your browser’s maker may hear you"}. Share nothing private.
          </p>
        </form>
      </section>
    </main>
  );
}
