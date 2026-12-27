import { Fragment, type SubmitEvent, useEffect, useRef, useState } from "react";
import { ApiError, call, type Profile, rupees } from "./api";
import { Basket as BasketPanel } from "./Basket";
import { isSameCart, whatChanged } from "./cards";
import { DishCards } from "./DishCards";
import { addEvent, askedAbout, type ChatEvent, type Line, needsYes, readEvents } from "./events";
import { Hello } from "./Hello";
import { Icon } from "./Icon";
import { McpPanel } from "./McpPanel";
import { picks } from "./picks";
import { ToolStep } from "./ToolStep";
import type { Basket } from "./useBasket";
import { useVoice } from "./useVoice";
import { canListen } from "./voice";
import { Words } from "./Words";

type Props = {
  hidden: boolean;
  profile: Profile;
  question: string; // from another page. Genie answers it as soon as it can
  onAsked: () => void;
  onLogOut: () => void;
  basket: Basket;
  onChange: () => void; // the cart or an order may have changed
};

/** The Genie page: MCP calls and the cart on the left, and the chat on the right. */
export function Chat({ hidden, profile, question, onAsked, onLogOut, basket, onChange }: Props) {
  const [lines, setLines] = useState<Line[]>([]);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(true); // until the earlier chat is here
  const { cart, setCart, orders } = basket;
  const latestTurn = useRef(0); // the last turn on this screen, so an old screen can't say yes
  const scroller = useRef<HTMLDivElement>(null);
  const follows = useRef(true); // the person is at the end of the chat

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

  // An order that moves on says so in the chat. Nothing is said about how things were at first.
  const knownOrders = useRef(orders);
  useEffect(() => {
    const news = whatChanged(knownOrders.current, orders);
    knownOrders.current = orders;
    if (news.length) {
      setLines((before) => [...before, ...news.map((text): Line => ({ kind: "news", text }))]);
    }
  }, [orders]);

  const voice = useVoice({ onWords: setMessage, onSpoken: (words) => send(words) });
  const isTalking = voice.state !== "off";

  // On another page nobody expects an open microphone.
  useEffect(() => {
    if (hidden) voice.talk.stop();
  }, [hidden]);

  async function send(text: string) {
    voice.talk.wait();
    follows.current = true;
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
        if (["tool_finished", "moved_on"].includes(event.kind)) onChange();
        if (event.kind === "done") {
          latestTurn.current = event.data.latest_turn ?? latestTurn.current;
          finished = true;
        }
      }
      if (!finished) throw new Error("cut off");
    } catch (error) {
      if (error instanceof ApiError) {
        explain(error);
        answer = error.message;
      } else {
        const lost = "The connection was lost. Reload in a minute, and look at your cart and orders first.";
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
    setBusy(true);
    await call("DELETE", "/chat").then(loadChat).catch(explain);
    setBusy(false);
  }

  const ask = busy ? undefined : send;
  const isEmpty = lines.every((line) => line.kind === "news");
  // If the cart changed after the question, a yes can't work any more, so don't offer it.
  const waiting =
    !busy && cart && isSameCart(cart, askedAbout(lines)) ? needsYes(lines) : undefined;
  const yes = waiting?.text === "place_order" ? "Yes, order it anyway" : "Yes, place this order";
  const isWaiting = Boolean(waiting);

  // Follow what is new, unless the person has scrolled up to read.
  useEffect(() => {
    const view = scroller.current;
    if (!view || isEmpty || !follows.current) return; // an empty chat stays at its top
    view.scrollTo({ top: view.scrollHeight });
    const answers = view.querySelectorAll<HTMLElement>(":scope > .genie");
    const answer = answers[answers.length - 1];
    // A long answer is read from its start. But a yes button must be in view.
    if (!busy && !isWaiting && answer && view.scrollTop > answer.offsetTop) {
      view.scrollTo({ top: answer.offsetTop - 12 });
    }
  }, [lines, busy, hidden, isWaiting]);

  return (
    <main className="genie-page" hidden={hidden}>
      <div className="left">
        <McpPanel calls={lines.filter((line) => line.kind === "tool")} />
        <BasketPanel
          cart={cart}
          orders={orders}
          onCart={setCart}
          onChange={onChange}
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
        <div
          className="scroll"
          aria-live="polite"
          ref={scroller}
          onWheel={() => (follows.current = false)}
          onTouchMove={() => (follows.current = false)}
          onScroll={({ currentTarget: view }) => {
            if (view.scrollHeight - view.scrollTop - view.clientHeight < 40) follows.current = true;
          }}
        >
          {isEmpty && <Hello profile={profile} onAsk={ask} />}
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
                    onChange={onChange}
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
              {yes}, {rupees(cart!.total_rupees)}
            </button>
          )}
        </div>
        <form onSubmit={submit}>
          {voice.problem && (
            <p className="problem" role="alert">
              {voice.problem}
            </p>
          )}
          <input
            aria-label="Message to Genie"
            placeholder={isTalking ? "Just talk. English, Hindi or Hinglish" : "English or Hinglish"}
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
