import { type FormEvent, useEffect, useState } from "react";
import { type Overview, get, send, session, useLive } from "./api";
import { Live } from "./Live";
import { Campaigns, Clips, Numbers, Personas, Review, Settings, Sharing, TryIt } from "./Pages";
import { Act } from "./ui";

const TABS = [
  ["live", "Live"], ["review", "Review"], ["campaigns", "Campaigns"], ["sharing", "Sharing"], ["clips", "Clips"],
  ["numbers", "Numbers"], ["personas", "Personas"], ["try", "Try it"], ["settings", "Settings"],
] as const;

const route = () => location.hash.replace(/^#\/?/, "").split("/");

export function App() {
  const [signedIn, setSignedIn] = useState(!!session.token);
  const [[page, id = ""], setRoute] = useState(route);
  useEffect(() => {
    const go = () => setRoute(route());
    const out = () => setSignedIn(false);
    addEventListener("hashchange", go);
    addEventListener("signed-out", out);
    return () => {
      removeEventListener("hashchange", go);
      removeEventListener("signed-out", out);
    };
  }, []);
  if (!signedIn) return <SignIn done={() => setSignedIn(true)} />;
  return <Shell page={page || "live"} id={id} />;
}

function Shell({ page, id }: { page: string; id: string }) {
  const { data: o, reload } = useLive<Overview>("/overview", 4000);
  const off = o?.kill_switch;
  return (
    <>
      <header className="top">
        <a className="brand" href="#/live">Baitline</a>
        <nav aria-label="Main">
          {TABS.map(([k, name]) => (
            <a key={k} href={`#/${k}`} aria-current={page === k ? "page" : undefined}>
              {name}
              {k === "review" && !!o?.review_queue && <b>{o.review_queue}</b>}
              {k === "live" && !!o?.active && <b>{o.active}</b>}
            </a>
          ))}
        </nav>
        <Act kind={off ? "" : "stop"} confirm={off ? undefined : "Stop every conversation now and refuse new ones?"}
          run={async () => { await send("/kill-switch", { on: !off }); await reload(); }}>
          {off ? "Start answering again" : "Stop everything"}
        </Act>
      </header>
      {off && <p className="stopped" role="alert">Everything is stopped. Baitline is not answering anyone.</p>}
      {page === "live" && <Live id={id} />}
      {page === "review" && <Review />}
      {page === "campaigns" && <Campaigns />}
      {page === "sharing" && <Sharing />}
      {page === "clips" && <Clips />}
      {page === "numbers" && <Numbers o={o} />}
      {page === "personas" && <Personas />}
      {page === "try" && <TryIt />}
      {page === "settings" && <Settings />}
    </>
  );
}

function SignIn({ done }: { done: () => void }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    session.token = token.trim();
    try {
      await get("/overview");
      done();
    } catch (err) {
      session.token = "";
      setError((err as Error).message === "Bad token" ? "That token does not match BAITLINE_ADMIN_TOKEN." : (err as Error).message);
    }
  };
  return (
    <main className="signin">
      <h1>Baitline</h1>
      <form onSubmit={submit}>
        <label>Operator token <input type="password" autoComplete="current-password" value={token} onChange={(e) => setToken(e.target.value)} /></label>
        <button type="submit">Sign in</button>
        {error && <p className="error" role="alert">{error}</p>}
      </form>
      <p className="quiet">It is the BAITLINE_ADMIN_TOKEN value in your .env file.</p>
    </main>
  );
}
