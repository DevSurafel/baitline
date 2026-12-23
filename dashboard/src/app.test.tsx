import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "./App";
import { sentence, session, span } from "./api";

const overview = {
  kill_switch: false, active: 1, flagged: 0, review_queue: 2, spent_today_usd: 0, daily_budget_usd: 5, costs: [],
  stats: { conversations: 1, time_wasted_s: 90, time_note: "", top_scam_types_7d: [] },
};
let calls: { url: string; body?: string; auth?: string }[] = [];
let status = 200;

beforeEach(() => {
  calls = [];
  status = 200;
  location.hash = "";
  vi.stubGlobal("fetch", async (url: string, init: RequestInit = {}) => {
    calls.push({ url, body: init.body as string, auth: (init.headers as Record<string, string>).Authorization });
    const data = status !== 200 ? { detail: "Bad token" } : url.startsWith("/api/overview") ? overview : [];
    return new Response(JSON.stringify(data), { status });
  });
});
afterEach(() => {
  cleanup();
  session.token = "";
});

test("asks for the token and explains a wrong one", async () => {
  status = 401;
  render(<App />);
  fireEvent.change(screen.getByLabelText(/Operator token/), { target: { value: "nope" } });
  fireEvent.click(screen.getByText("Sign in"));
  await screen.findByText(/does not match BAITLINE_ADMIN_TOKEN/);
  expect(session.token).toBe("");
});

test("the stop button asks first and then stops everything", async () => {
  session.token = "t";
  const ask = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
  vi.stubGlobal("confirm", ask);
  render(<App />);
  fireEvent.click(await screen.findByText("Stop everything"));
  expect(calls.some((c) => c.url === "/api/kill-switch")).toBe(false);
  fireEvent.click(screen.getByText("Stop everything"));
  await waitFor(() => expect(calls.find((c) => c.url === "/api/kill-switch")?.body).toBe('{"on":true}'));
  expect(calls.every((c) => c.auth === "Bearer t")).toBe(true);
});

test("plain words", () => {
  expect(span(45)).toBe("45 s");
  expect(span(3725)).toBe("1 h 2 min");
  expect(sentence("bank_impersonation")).toBe("Bank impersonation");
});
