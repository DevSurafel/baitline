import { useEffect, useState } from "react";
import { type Campaign, type Indicator, type Overview, blob, get, save, send, sentence, span, useLive, when, words } from "./api";
import { Act, State, Tape } from "./ui";

export function Review() {
  const [status, setStatus] = useState("queue");
  const { data, error, reload } = useLive<Indicator[]>(`/indicators?status=${status}`);
  const decide = (id: number, approve: boolean) => async () => {
    await send(`/indicators/${id}/review`, { approve });
    await reload();
  };
  return (
    <main>
      <h1>Review</h1>
      <p className="lead">Approve a detail only if the transcript supports it. Phone numbers and bank accounts often belong to other victims, so they are never made public.</p>
      <div className="bar">
        <label>Show <select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="queue">waiting for a decision</option><option value="approved">approved</option><option value="rejected">rejected</option>
        </select></label>
      </div>
      <State error={error} loading={!data && !error} empty={data?.length === 0 && "Nothing here."} />
      <ul className="cards">
        {data?.map((i) => (
          <li key={i.id}>
            <div>
              <span className="quiet">{sentence(i.type)}{i.details.chain && `, ${i.details.chain}`}{i.details.legitimate_service === "yes" && ", a legitimate service"}</span>
              <p className="value">{i.value}</p>
              <p className="quiet">{Math.round(i.confidence * 100)}% confidence from {i.sightings} conversation{i.sightings === 1 ? "" : "s"}{i.status === "corroborated" && ", corroborated"}{i.screening.count !== undefined && `, ${i.screening.count} on Chainabuse`}</p>
              {i.evidence.map((e) => <blockquote key={e.conversation}>{e.quote} <a href={`#/live/${e.conversation}`}>Read it</a></blockquote>)}
            </div>
            <div className="bar">
              {i.status !== "approved" && <Act run={decide(i.id, true)}>Approve</Act>}
              {i.status !== "rejected" && <Act run={decide(i.id, false)}>Reject</Act>}
              {["crypto_address", "domain"].includes(i.type) && <Act kind="plain" run={async () => { await send(`/indicators/${i.id}/screen`); await reload(); }}>Check on Chainabuse</Act>}
              {i.public && <Act kind="plain" confirm="Send this to Chainabuse with your API key?" run={() => send(`/indicators/${i.id}/report`)}>Report to Chainabuse</Act>}
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}

export function Campaigns() {
  const { data, error } = useLive<Campaign[]>("/campaigns");
  return (
    <main>
      <h1>Campaigns</h1>
      <p className="lead">Conversations that share a detail or follow the same script.</p>
      <State error={error} loading={!data && !error} empty={data?.length === 0 && "No links yet. Two related conversations are enough to start one."} />
      {data?.map((c) => (
        <article key={c.id} className="campaign">
          <h2>{sentence(c.scam_type)}{c.impersonated && `, posing as ${c.impersonated}`}</h2>
          <p>{c.conversations} conversations and {span(c.time_wasted_s)} wasted, {when(c.first_seen)} to {when(c.last_seen)}.</p>
          <p className="quiet">Linked by {c.why.join("; ")}.</p>
          <ol className="timeline">{c.timeline.map((t) => <li key={t.conversation}><a href={`#/live/${t.conversation}`}>{when(t.at)}</a> by {words(t.channel)}</li>)}</ol>
        </article>
      ))}
    </main>
  );
}

interface Recipients { public_key: string; recipients: { id: string; name: string; kind: string; contact: string; active: boolean }[] }

export function Sharing() {
  const { data, error, reload } = useLive<Recipients>("/recipients");
  const log = useLive<{ at: string; actor: string; action: string }[]>("/audit?limit=30");
  const [f, setF] = useState({ name: "", kind: "bank", contact: "" });
  const [token, setToken] = useState("");
  return (
    <main>
      <h1>Sharing</h1>
      <h2>Public feed</h2>
      <p className="lead">Approved scam domains, checksum-valid crypto addresses and script patterns. Nothing else can get in.</p>
      <div className="bar">{(["json", "csv", "stix"] as const).map((x) => (
        <Act key={x} run={async () => save(await blob(`/export/feed.${x}`), `baitline-feed.${x === "stix" ? "stix.json" : x}`)}>Download {x === "stix" ? "STIX 2.1" : x.toUpperCase()}</Act>
      ))}</div>
      <h2>Trusted recipients</h2>
      <p className="lead">People you know at a bank, telecom or police force. They get everything, including phone numbers and bank accounts. Every export is logged.</p>
      <State error={error} loading={!data && !error} empty={data?.recipients.length === 0 && "No recipients yet."} />
      <ul className="cards">{data?.recipients.map((r) => (
        <li key={r.id}><div><b>{r.name}</b><p className="quiet">{sentence(r.kind)}, {r.contact}{!r.active && ", access removed"}</p></div>
          {r.active && <div className="bar">
            <Act run={async () => { const b = await send(`/recipients/${r.id}/bundle`); save(new Blob([JSON.stringify(b, null, 2)]), `bundle-${r.name}.json`); await log.reload(); }}>Download signed bundle</Act>
            <Act kind="plain" run={async () => { await send(`/recipients/${r.id}`, undefined, "DELETE"); await reload(); }}>Remove access</Act>
          </div>}</li>
      ))}</ul>
      <form onSubmit={(e) => e.preventDefault()}>
        <h3>Add a recipient</h3>
        <label>Name <input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
        <label>Type <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          {["bank", "telco", "law_enforcement", "platform", "researcher"].map((k) => <option key={k} value={k}>{sentence(k)}</option>)}
        </select></label>
        <label>Contact <input value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} /></label>
        <Act run={async () => { const r = await send<{ token: string }>("/recipients", f); setToken(r.token); setF({ ...f, name: "", contact: "" }); await reload(); }}>Add recipient</Act>
      </form>
      {token && <p role="status">Give them this access token now. It is not shown again. <code>{token}</code></p>}
      {data && <p className="quiet">Your public key, so they can check signatures: <code>{data.public_key}</code></p>}
      <h2>Log</h2>
      <table><tbody>{log.data?.map((l, i) => <tr key={i}><td>{when(l.at)}</td><td>{sentence(l.action)}</td><td>{l.actor}</td></tr>)}</tbody></table>
    </main>
  );
}

type PersonaData = Record<string, unknown> & { id: string; name: string; age: number; accent: string; summary: string; backstory: string; quirks: string[]; stall_tactics: string[]; knowledge_limits: string[] };
const LISTS = [["quirks", "Quirks"], ["stall_tactics", "Rambles, one per line"], ["knowledge_limits", "Knows nothing about"]] as const;

export function Personas() {
  const { data, error, reload } = useLive<PersonaData[]>("/personas");
  const [p, setP] = useState<PersonaData | null>(null);
  const [saved, setSaved] = useState("");
  return (
    <main>
      <h1>Personas</h1>
      <State error={error} loading={!data && !error} />
      <ul className="people">{data?.map((x) => (
        <li key={x.id}><button type="button" aria-pressed={p?.id === x.id} onClick={() => { setP(structuredClone(x)); setSaved(""); }}><b>{x.name}, {x.age}</b><span>{x.summary}</span></button></li>
      ))}</ul>
      {p && (
        <form onSubmit={(e) => e.preventDefault()}>
          <h2>{p.name}</h2>
          <label>Name <input value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></label>
          <label>Age <input type="number" min={18} max={100} value={p.age} onChange={(e) => setP({ ...p, age: +e.target.value })} /></label>
          <label>Summary <input value={p.summary} onChange={(e) => setP({ ...p, summary: e.target.value })} /></label>
          <label>Backstory <textarea rows={4} value={p.backstory} onChange={(e) => setP({ ...p, backstory: e.target.value })} /></label>
          {LISTS.map(([k, name]) => (
            <label key={k}>{name} <textarea rows={5} value={p[k].join("\n")} onChange={(e) => setP({ ...p, [k]: e.target.value.split("\n") })} /></label>
          ))}
          <Act run={async () => {
            const clean = { ...p };
            for (const [k] of LISTS) clean[k] = p[k].map((s) => s.trim()).filter(Boolean);
            await send(`/personas/${p.id}`, clean, "PUT");
            setSaved("Persona saved. New conversations use it.");
            await reload();
          }}>Save persona</Act>
          {saved && <p role="status">{saved}</p>}
          <p className="quiet">Facts, voices and pacing live in the persona's YAML file.</p>
        </form>
      )}
    </main>
  );
}

export function Clips() {
  const { data, error } = useLive<{ id: string; kind: string; conversation: string; created_at: string }[]>("/clips");
  return (
    <main>
      <h1>Clips</h1>
      <p className="lead">Every number, name and address is masked, but watch each clip to the end before you share it.</p>
      <State error={error} loading={!data && !error} empty={data?.length === 0 && "No clips yet. Open a conversation you marked as a scam and choose Make a clip."} />
      <ul className="clips">{data?.map((c) => <ClipItem key={c.id} {...c} />)}</ul>
    </main>
  );
}

function ClipItem({ id, kind, created_at }: { id: string; kind: string; created_at: string }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    let made = "";
    void blob(`/clips/${id}/file`).then((b) => setUrl((made = URL.createObjectURL(b))), () => undefined);
    return () => URL.revokeObjectURL(made);
  }, [id]);
  return (
    <li>
      {url && (kind === "png" ? <img src={url} alt="Masked chat between a scammer and a decoy" /> : <video src={url} controls />)}
      <p>{when(created_at)} {url && <a href={url} download={`baitline-${id.slice(0, 8)}.${kind}`}>Download</a>}</p>
    </li>
  );
}

export function Numbers({ o }: { o: Overview | null }) {
  if (!o) return <main><State error="" loading /></main>;
  return (
    <main>
      <h1>{span(o.stats.time_wasted_s)} of scammers' time, gone</h1>
      <p className="lead">Across {o.stats.conversations} real conversation{o.stats.conversations === 1 ? "" : "s"}. Simulations are not counted. {o.stats.time_note}</p>
      <h2>Top scam types this week</h2>
      {o.stats.top_scam_types_7d.length ? <table><tbody>{o.stats.top_scam_types_7d.map((t) => <tr key={t.type}><th scope="row">{t.type}</th><td>{t.count}</td></tr>)}</tbody></table> : <p className="empty">Nothing yet this week.</p>}
      <h2>Costs</h2>
      <p>{o.spent_today_usd.toFixed(2)} USD spent today{o.daily_budget_usd > 0 && ` of ${o.daily_budget_usd.toFixed(2)}`}. Prices come from your settings; a price of 0 is not counted.</p>
      <table><tbody>{o.costs.map((c) => <tr key={c.provider + c.kind}><th scope="row">{sentence(c.provider)}</th><td>{Math.round(c.units).toLocaleString()} {words(c.kind)}</td><td>{c.usd.toFixed(2)} USD</td></tr>)}</tbody></table>
    </main>
  );
}

interface Cfg {
  jurisdiction: { code: string; consent: string; ai_disclosure: string; note: string }; legal_checklist_confirmed: boolean; store_audio: boolean;
  recording_notice: string; llm: { provider: string; model: string }; voice: Record<string, string>; limits: Record<string, number>;
  review_mode: string; public_feed: boolean; public_stats: boolean; canary_links: boolean; channels_on: string[];
  channels: { provider: string; in_character: boolean; reason: string; url: string; permission: boolean }[];
}

export function Settings() {
  const { data: c, error } = useLive<Cfg>("/settings");
  if (!c) return <main><State error={error} loading={!error} /></main>;
  const rows: [string, string][] = [
    ["Jurisdiction", c.jurisdiction.code === "UNSET" ? "Not set" : `${c.jurisdiction.code}: ${words(c.jurisdiction.consent)} consent to recording`],
    ["Legal checklist", c.legal_checklist_confirmed ? "Confirmed" : "Not confirmed"],
    ["Audio recording", c.store_audio ? "On" : "Off, transcripts only"],
    ["Recording notice", c.recording_notice || "None"],
    ["Language model", c.llm.provider === "scripted" ? "None, scripted lines" : c.llm.model],
    ["Speech", `${sentence(c.voice.stt)} in, ${sentence(c.voice.tts)} out`],
    ["Limits", Object.entries(c.limits).map(([k, v]) => `${words(k)} ${v}`).join(", ")],
    ["Public feed", c.public_feed ? "On" : "Off"], ["Public stats page", c.public_stats ? "On, at /public" : "Off"],
    ["Canary links", c.canary_links ? "On" : "Off"], ["Channels running", c.channels_on.map(words).join(", ") || "None"],
  ];
  return (
    <main>
      <h1>Settings</h1>
      <p className="lead">Change these in the .env file, then restart the server.</p>
      <table><tbody>{rows.map(([k, v]) => <tr key={k}><th scope="row">{k}</th><td>{v}</td></tr>)}</tbody></table>
      <h2>Where personas may stay in character</h2>
      <table><tbody>{c.channels.map((x) => (
        <tr key={x.provider}><th scope="row">{sentence(x.provider)}</th><td>{x.in_character ? "In character" : "Says it is an AI first"}{x.permission && ", written permission recorded"}</td>
          <td>{x.reason} {x.url.startsWith("http") && <a href={x.url} target="_blank" rel="noreferrer">Read the rule</a>}</td></tr>
      ))}</tbody></table>
    </main>
  );
}

export function TryIt() {
  const [sess, setSess] = useState(() => crypto.randomUUID());
  const [people, setPeople] = useState<PersonaData[]>([]);
  const [who, setWho] = useState("margaret");
  const [line, setLine] = useState("");
  const [log, setLog] = useState<{ me: boolean; text: string; state?: string }[]>([]);
  const [over, setOver] = useState(false);
  useEffect(() => void get<PersonaData[]>("/personas").then(setPeople, () => undefined), []);
  const say = async () => {
    const t = line.trim();
    if (!t) return;
    setLine("");
    setLog((l) => [...l, { me: true, text: t }]);
    const r = await send<{ reply: string | null; state?: string; ends?: boolean }>("/simulator", { session: sess, text: t, persona: who });
    if (r.reply) setLog((l) => [...l, { me: false, text: r.reply!, state: r.state }]);
    if (!r.reply || r.ends) setOver(true);
  };
  return (
    <main>
      <h1>Try it: you are the scammer</h1>
      <p className="lead">Nothing leaves this server. Open with something like "Hello, this is Microsoft, your computer has a virus."</p>
      <div className="bar">
        <label>Talk to <select value={who} disabled={log.length > 0} onChange={(e) => setWho(e.target.value)}>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
        {log.length > 0 && <button type="button" onClick={() => { setSess(crypto.randomUUID()); setLog([]); setOver(false); }}>Start again</button>}
      </div>
      <Tape states={log.filter((l) => !l.me).map((l) => l.state ?? "")} />
      <ol className="transcript">{log.map((l, i) => <li key={i} className={l.me ? "scammer" : "persona"}><p>{l.text}</p></li>)}</ol>
      {over ? <p role="status">The conversation is over. <a href="#/live">See the report</a></p> : (
        <form className="say" onSubmit={(e) => e.preventDefault()}>
          <input aria-label="Your line" value={line} maxLength={4000} onChange={(e) => setLine(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.currentTarget.form?.querySelector("button")?.click(); } }} />
          <Act run={say}>Say it</Act>
        </form>
      )}
    </main>
  );
}
