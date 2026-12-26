import { useEffect, useReducer, useState } from "react";
import { ApiError, call, LOGGED_OUT, type Profile } from "./api";
import { Bar } from "./Bar";
import { Chat } from "./Chat";
import { ConnectPage } from "./ConnectPage";
import { Explore } from "./Explore";
import { Facts } from "./Facts";
import { History } from "./History";
import { Home } from "./Home";
import { Icon, type IconName } from "./Icon";
import { MyKey } from "./MyKey";
import { ProfileWindow } from "./ProfileWindow";
import { useView } from "./useView";
import { Welcome } from "./Welcome";

const PAGES = {
  home: ["Home", "home"],
  genie: ["Genie", "chat"],
  explore: ["Explore", "explore"],
  history: ["History", "history"],
  connect: ["Connect", "connect"],
} satisfies Record<string, [string, IconName]>;
const NAMES = Object.keys(PAGES) as (keyof typeof PAGES)[];

/** The first page for visitors, and the app for everyone who is logged in. */
export function App() {
  const [profile, setProfile] = useState<Profile | null>();
  const [problem, setProblem] = useState("");
  const [question, setQuestion] = useState(""); // for Genie, from another page

  useEffect(() => {
    call("GET", "/profile")
      .then((reply) => reply.json())
      .then(setProfile)
      .catch((error: ApiError) =>
        error.status === 401 ? setProfile(null) : setProblem(error.message),
      );
  }, []);

  // The server says that this login has ended, for example after a log out on another device.
  useEffect(() => {
    const end = () => setProfile(null);
    addEventListener(LOGGED_OUT, end);
    return () => removeEventListener(LOGGED_OUT, end);
  }, []);

  if (problem) return <p className="notice">{problem}</p>;
  if (profile === undefined) return <p className="notice">Waking up the kitchen…</p>;
  if (profile === null) {
    return (
      <Welcome
        onLogIn={(who, craving = "") => {
          setQuestion(craving);
          setProfile(who);
          location.hash = "";
        }}
      />
    );
  }
  return (
    <LoggedIn
      profile={profile}
      onChange={setProfile}
      onLogOut={() => setProfile(null)}
      question={question}
      onQuestion={setQuestion}
    />
  );
}

type Props = {
  profile: Profile;
  onChange: (profile: Profile) => void;
  onLogOut: () => void;
  question: string;
  onQuestion: (question: string) => void;
};

function LoggedIn({ profile, onChange, onLogOut, question, onQuestion }: Props) {
  const view = useView(NAMES, "genie");
  const [showProfile, setShowProfile] = useState(false);
  const [token, setToken] = useState<string>(); // a new key, kept until the tab is reloaded
  const [problem, setProblem] = useState("");
  // Goes up when the user changes the cart or the profile, on any page.
  const [edits, edited] = useReducer((before: number) => before + 1, 0);

  /** Take a question from another page to Genie. */
  function ask(text: string) {
    onQuestion(text);
    location.hash = "genie";
  }

  async function logOut() {
    try {
      await call("POST", "/logout");
    } catch (error) {
      // Only a 401 means that we are logged out already. Never pretend it.
      if ((error as ApiError).status !== 401) return setProblem((error as Error).message);
    }
    onLogOut();
  }

  return (
    <>
      <Bar
        home="#home"
        items={NAMES.map((name) => ({
          href: `#${name}`,
          label: PAGES[name][0],
          icon: PAGES[name][1],
          current: view === name,
        }))}
      >
        <button aria-label="Profile" onClick={() => setShowProfile(true)}>
          <Icon name="person" />
          <span>Profile</span>
        </button>
        <button aria-label="Log out" title="Log out" onClick={logOut}>
          <Icon name="out" />
        </button>
      </Bar>
      {problem && (
        <p className="problem page" role="alert">
          You are still logged in. {problem}
        </p>
      )}
      {/* Genie stays loaded behind the other pages, so an answer isn't lost halfway. */}
      <Chat
        hidden={view !== "genie"}
        profile={profile}
        question={question}
        onAsked={() => onQuestion("")}
        onLogOut={onLogOut}
        edits={edits}
        onEdit={edited}
      />
      {view === "home" && (
        <Home
          onSearch={(craving) => (craving ? ask(craving) : (location.hash = "genie"))}
          start={
            <>
              <p className="or">Our server checks every dish against your profile</p>
              <Facts profile={profile} />
            </>
          }
          connect={<MyKey profile={profile} token={token} onToken={setToken} />}
        />
      )}
      {view === "explore" && <Explore profile={profile} onAdded={edited} />}
      {view === "history" && <History onAsk={ask} />}
      {view === "connect" && (
        <ConnectPage profile={profile} token={token} onToken={setToken} />
      )}
      {showProfile && (
        <ProfileWindow
          profile={profile}
          onChange={(changedProfile) => {
            onChange(changedProfile);
            edited(); // a new allergy can make the cart unsafe
          }}
          onClose={() => setShowProfile(false)}
        />
      )}
    </>
  );
}
