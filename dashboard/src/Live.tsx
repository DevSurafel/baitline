import { useEffect, useRef, useState } from "react";
import { type Conv, type Detail, save, send, sentence, span, text, useLive, when, words } from "./api";
import { Act, State, Tape } from "./ui";

export function Live({ id }: { id: string }) {
  const [filter, setFilter] = useState("");
  const list = useLive<Conv[]>(`/conversations${filter}`, 3000);
  return (
    <div className={`split ${id ? "has-detail" : ""}`}>
      <section className="list" aria-label="Conversations">
        <div className="bar">
          <label>
            Show{" "}
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">everything</option>
              <option value="?status=active">talking now</option>
              <option value="?flagged=true">possible real people</option>
            </select>
          </label>
        </div>
        <State error={list.error} loading={!list.data && !list.error}
          empty={list.data?.length === 0 && <>Nobody has called yet. Open <a href="#/try">Try it</a> and play the scammer yourself.</>} />
        <ul>
          {list.data?.map((c) => (
            <li key={c.id}>
              <a href={`#/live/${c.id}`} aria-current={c.id === id ? "true" : undefined}>
                <span className="row">
                  <b>{c.impersonated ? `"${c.impersonated}"` : sentence(c.scam_type) || "Unknown caller"}</b>
                  <span>{span(c.time_wasted_s)}</span>
                </span>
                <span className="row quiet">
                  <span>{sentence(c.persona)} by {words(c.channel)}</span>
                  <span className={c.status === "active" ? "on" : ""}>{c.status === "active" ? "Talking" : when(c.last_at)}</span>
                </span>
                {c.flagged && !c.human_review && <span className="flag">Check this one: possibly a real person</span>}
                <Tape states={c.tape} />
              </a>
            </li>
          ))}
        </ul>
      </section>
      {id ? <Conversation id={id} onChange={list.reload} /> : (
        <section className="detail hint"><p className="empty">Choose a conversation to read along.</p></section>
      )}
    </div>
  );
}

const BODIES = [
  ["us-ftc", "FTC ReportFraud (US)"], ["us-ic3", "FBI IC3 (US)"], ["uk-report-fraud", "Report Fraud (UK)"],
  ["au-scamwatch", "Scamwatch (Australia)"], ["au-reportcyber", "ReportCyber (Australia)"],
];

function Conversation({ id, onChange }: { id: string; onChange: () => void }) {
  const { data: d, error, reload } = useLive<Detail>(`/conversations/${id}`, 2000);
  const [body, setBody] = useState(BODIES[0][0]);
  const [range, setRange] = useState<[number, number]>([0, 6]);
  const [note, setNote] = useState("");
  const end = useRef<HTMLLIElement>(null);
  const count = d?.transcript.length ?? 0;
  const active = d?.status === "active";
  useEffect(() => {
    if (active) end.current?.scrollIntoView({ block: "nearest" });
  }, [count, active]);
  if (!d) return <section className="detail"><State error={error} loading={!error} /></section>;
  const refresh = async () => {
    await reload();
    onChange();
  };
  return (
    <section className="detail" aria-label="Conversation">
      <a className="back" href="#/live">All conversations</a>
      <header>
        <h2>{d.impersonated ? `"${d.impersonated}"` : sentence(d.scam_type)} and {sentence(d.persona)}</h2>
        <p className="quiet">
          {sentence(d.scam_type)} by {words(d.channel)} from {d.counterpart}. {span(d.time_wasted_s)} wasted.{" "}
          {active ? `Now: ${words(d.state)}.` : `Ended: ${words(d.end_reason)}.`}{" "}
          {d.in_character ? "In character." : "The AI was disclosed."}
        </p>
        <div className="bar">
          {active && <Act kind="stop" run={async () => { await send(`/conversations/${id}/end`); await refresh(); }}>End this conversation</Act>}
          {d.human_review
            ? <span className="quiet">You marked this as {d.human_review === "scam" ? "a scam" : "a real person"}.</span>
            : <>
              <Act run={async () => { await send(`/conversations/${id}/review`, { verdict: "scam" }); await refresh(); }}>It is a scam</Act>
              <Act run={async () => { await send(`/conversations/${id}/review`, { verdict: "real_person" }); await refresh(); }}>It is a real person</Act>
            </>}
          <Act kind="plain" confirm="Delete this conversation, its recording and its clips? This cannot be undone."
            run={async () => { await send(`/conversations/${id}`, undefined, "DELETE"); onChange(); location.hash = "#/live"; }}>Delete</Act>
        </div>
        {d.flagged && !d.human_review && <p className="flag" role="status">{sentence(d.flag_reason)}</p>}
      </header>
      <ol className="transcript">
        {d.transcript.map((t, i) => (
          <li key={t.idx} className={t.role} ref={i === count - 1 ? end : undefined} id={`turn-${t.idx}`}>
            <p>{t.text}</p>
            {t.role === "persona" && (
              <small>
                {sentence(t.tactic === "fixed" ? "set reply" : t.tactic)}
                {t.interrupted && ", interrupted"}
                {t.rejected.length > 0 && (
                  <details>
                    <summary>{t.rejected.length} blocked first</summary>
                    <ul>{t.rejected.map((r, k) => <li key={k}>{r.text || "(no text)"} <b>{r.problems.map(words).join(", ")}</b></li>)}</ul>
                  </details>
                )}
              </small>
            )}
          </li>
        ))}
      </ol>
      <div className="findings">
        <h3>What they gave away</h3>
        {d.report?.indicators.length ? (
          <table>
            <tbody>
              {d.report.indicators.map((i) => (
                <tr key={i.type + i.value}>
                  <th scope="row">{sentence(i.type)}</th>
                  <td className="value">{i.value}</td>
                  <td><a href={`#/live/${id}`} onClick={() => document.getElementById(`turn-${i.evidence.turn}`)?.scrollIntoView({ block: "center" })}>Show where</a></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : <p className="empty">Nothing yet.</p>}
        {!!d.report?.script_steps.length && <><h3>Script so far</h3><ol className="steps">{d.report.script_steps.map((s) => <li key={s}>{sentence(s)}</li>)}</ol></>}
        <h3>Report it</h3>
        <div className="bar">
          <select aria-label="Reporting body" value={body} onChange={(e) => setBody(e.target.value)}>
            {BODIES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <Act run={async () => save(new Blob([await text(`/conversations/${id}/template/${body}`)]), `report-${body}.txt`)}>Download report text</Act>
        </div>
        <p className="quiet">You submit it by hand on their website.</p>
        <h3>Make a clip</h3>
        {d.moments.length > 0 && <ul className="moments">{d.moments.map((m) => (
          <li key={m.start}><button type="button" onClick={() => setRange([m.start, m.end])}>Turns {m.start} to {m.end}</button> {m.reasons.join(", ")}</li>
        ))}</ul>}
        <div className="bar">
          <label>From turn <input type="number" min={0} max={count - 1} value={range[0]} onChange={(e) => setRange([+e.target.value, range[1]])} /></label>
          <label>to <input type="number" min={0} max={count - 1} value={range[1]} onChange={(e) => setRange([range[0], +e.target.value])} /></label>
          {(["png", "mp4"] as const).filter((k) => k === "png" || d.has_audio).map((kind) => (
            <Act key={kind} run={async () => {
              await send(`/conversations/${id}/clips`, { start: range[0], end: range[1], kind });
              setNote("Clip made. Check it under Clips before you share it.");
            }}>{kind === "png" ? "Make picture" : "Make video"}</Act>
          ))}
        </div>
        {note && <p role="status">{note} <a href="#/clips">Open Clips</a></p>}
      </div>
    </section>
  );
}
