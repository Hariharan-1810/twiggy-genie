import { useEffect, useRef, useState } from "react";
import { Conversation, type State } from "./conversation";
import { beQuiet, listen, say } from "./voice";

type Props = {
  onWords: (words: string) => void; // shown while you speak
  onSpoken: (words: string) => void; // sent when you stop
};

/** The conversation behind the microphone button. See conversation.ts for how it works. */
export function useVoice(props: Props) {
  const [state, setState] = useState<State>("off");
  const [problem, setProblem] = useState("");
  const latest = useRef(props);
  latest.current = props;
  const [talk] = useState(
    () =>
      new Conversation(
        { listen, say, beQuiet },
        {
          state: setState,
          words: (words) => latest.current.onWords(words),
          spoken: (words) => latest.current.onSpoken(words),
          problem: setProblem,
        },
      ),
  );

  // Logging out closes the microphone, and so does going to another tab.
  useEffect(() => {
    const leave = () => document.hidden && talk.stop();
    document.addEventListener("visibilitychange", leave);
    return () => {
      document.removeEventListener("visibilitychange", leave);
      talk.stop();
    };
  }, []);

  function press() {
    setProblem("");
    if (state === "off") talk.start();
    else talk.stop();
  }

  return { state, problem, press, talk };
}
