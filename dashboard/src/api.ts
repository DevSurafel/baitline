import { useCallback, useEffect, useRef, useState } from "react";

const KEY = "baitline-token";
export const session = {
  get token(): string {
    try {
      return sessionStorage.getItem(KEY) ?? "";
    } catch {
      return "";
    }
  },
  set token(v: string) {
    try {
      if (v) sessionStorage.setItem(KEY, v);
      else sessionStorage.removeItem(KEY);
    } catch {
      /* private mode: the token lasts until the page closes */
    }
  },
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function call(path: string, method = "GET", body?: unknown): Promise<Response> {
  const r = await fetch(`/api${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${session.token}`,
      ...(body === undefined ? {} : { "Content-Type": "application/json" }),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!r.ok) {
    if (r.status === 401) {
      session.token = "";
      window.dispatchEvent(new Event("signed-out"));
    }
    const detail = await r.json().then((j) => j.detail, () => null);
    throw new ApiError(r.status, typeof detail === "string" ? detail : `The server answered ${r.status}`);
  }
  return r;
}

export const get = async <T,>(path: string): Promise<T> => (await call(path)).json();
export const send = async <T,>(path: string, body?: unknown, method = "POST"): Promise<T> =>
  (await call(path, method, body)).json();
export const text = async (path: string): Promise<string> => (await call(path)).text();
export const blob = async (path: string): Promise<Blob> => (await call(path)).blob();

export function save(data: Blob, name: string): void {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(data);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

/** Load once, then again every `every` ms while the tab is visible. */
export function useLive<T>(path: string | null, every = 0) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const latest = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const n = ++latest.current;
    try {
      const d = await get<T>(path);
      if (n === latest.current) {
        setData(d);
        setError("");
      }
    } catch (e) {
      if (n === latest.current) setError((e as Error).message);
    }
  }, [path]);
  useEffect(() => {
    setData(null);
    void reload();
    if (!every) return;
    const t = setInterval(() => document.visibilityState === "visible" && void reload(), every);
    return () => clearInterval(t);
  }, [reload, every]);
  return { data, error, reload };
}

export interface Conv {
  id: string; channel: string; provider: string; counterpart: string; persona: string; state: string;
  status: string; end_reason: string | null; in_character: boolean; flagged: boolean;
  flag_reason: string | null; human_review: string | null; has_audio: boolean; started_at: string;
  last_at: string; turns: number; scam_type: string | null; impersonated: string | null;
  time_wasted_s: number; tape: string[];
}
export interface Turn {
  idx: number; role: "scammer" | "persona" | "event"; text: string; state: string; tactic: string;
  at: string; source: string | null; rejected: { text: string; problems: string[] }[]; interrupted: boolean;
}
export interface ReportIndicator {
  type: string; value: string; confidence: number; evidence: { turn: number; quote: string };
}
export interface Detail extends Omit<Conv, "turns"> {
  transcript: Turn[];
  report: { script_steps: string[]; indicators: ReportIndicator[] } | null;
  moments: { start: number; end: number; score: number; reasons: string[] }[];
}
export interface Overview {
  kill_switch: boolean; active: number; flagged: number; review_queue: number; spent_today_usd: number;
  daily_budget_usd: number; costs: { provider: string; kind: string; units: number; usd: number }[];
  stats: { conversations: number; time_wasted_s: number; time_note: string; top_scam_types_7d: { type: string; count: number }[] };
}
export interface Indicator {
  id: number; type: string; value: string; confidence: number; status: string; sightings: number;
  public: boolean; screening: { count?: number }; details: Record<string, string>;
  evidence: { conversation: string; turn: number; quote: string }[];
}
export interface Campaign {
  id: string; scam_type: string; impersonated: string | null; conversations: number; first_seen: string;
  last_seen: string; time_wasted_s: number; common_steps: string[]; why: string[];
  timeline: { conversation: string; at: string; channel: string }[];
}

export const words = (s: string | null | undefined): string => (s ?? "").replaceAll("_", " ");
export const sentence = (s: string | null | undefined): string => {
  const w = words(s);
  return w.charAt(0).toUpperCase() + w.slice(1);
};
export function span(seconds: number): string {
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}
export const when = (iso: string): string =>
  new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
