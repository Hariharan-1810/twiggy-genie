import { useEffect, useState } from "react";
import { ApiError, call, type Profile } from "./api";
import { Chat } from "./Chat";
import { Welcome } from "./Welcome";

/** Shows the chat to a logged-in user, and the welcome page to everyone else. */
export function App() {
  const [profile, setProfile] = useState<Profile | null>();
  const [problem, setProblem] = useState("");

  useEffect(() => {
    call("GET", "/profile")
      .then((reply) => reply.json())
      .then(setProfile)
      .catch((error: ApiError) =>
        error.status === 401 ? setProfile(null) : setProblem(error.message),
      );
  }, []);

  if (problem) return <p className="notice">{problem}</p>;
  if (profile === undefined) return <p className="notice">Waking up the kitchen…</p>;
  if (profile === null) return <Welcome onLogIn={setProfile} />;
  return <Chat profile={profile} onChange={setProfile} onLogOut={() => setProfile(null)} />;
}
