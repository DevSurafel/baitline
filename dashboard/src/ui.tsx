import { useState, type ReactNode } from "react";

/** One block per persona turn, coloured by what the persona was doing. The longer, the better. */
export function Tape({ states }: { states: string[] }) {
  const real = states.filter(Boolean);
  if (!real.length) return null;
  return (
    <div className="tape" role="img" aria-label={`${real.length} replies, now ${real[real.length - 1].replaceAll("_", " ")}`}>
      {real.map((s, i) => (
        <i key={i} data-state={s} title={s.replaceAll("_", " ")} />
      ))}
    </div>
  );
}

/** A button that reports its own failure next to itself. */
export function Act({ run, children, kind = "", confirm }: {
  run: () => Promise<unknown>; children: ReactNode; kind?: string; confirm?: string;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return (
    <span className="act">
      <button
        type="button"
        className={kind}
        disabled={busy}
        onClick={async () => {
          if (confirm && !window.confirm(confirm)) return;
          setBusy(true);
          setError("");
          try {
            await run();
          } catch (e) {
            setError((e as Error).message);
          } finally {
            setBusy(false);
          }
        }}
      >
        {children}
      </button>
      {error && <span className="error" role="alert">{error}</span>}
    </span>
  );
}

export function State({ error, empty, loading }: { error: string; empty?: ReactNode; loading: boolean }) {
  if (error) return <p className="error" role="alert">{error}</p>;
  if (loading) return <p className="quiet">Loading</p>;
  return empty ? <p className="empty">{empty}</p> : null;
}
