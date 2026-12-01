// Backup scheduler: due-slot logic and dispatch/dedupe behaviour with a fake GitHub API (no network).
import test from "node:test";
import assert from "node:assert/strict";
import { dueSlots, run, GRACE_MIN, WINDOW_MIN } from "../../netlify/functions/dispatch.mjs";

const at = (iso) => new Date(iso);

test("slot is due only after the grace period and inside the window", () => {
  const names = (d) => dueSlots(d).map((x) => `${x.wf}@${x.slot.toISOString().slice(11, 16)}`);
  assert.ok(!names(at("2026-11-30T03:05:00Z")).includes("morning.yml@03:00"));  // morning 03:00: still in grace
  assert.ok(names(at("2026-11-30T03:05:00Z")).includes("seo-agent.yml@02:45")); // SEO 02:45: 20 min old -> due
  assert.ok(names(at("2026-11-30T03:12:00Z")).includes("morning.yml@03:00"));
  assert.ok(!names(at("2026-11-30T05:10:00Z")).includes("morning.yml@03:00"));  // past the 2 h window
  assert.ok(names(at("2026-11-30T16:15:00Z")).includes("summary.yml@16:00"));
  assert.equal(GRACE_MIN, 10); assert.equal(WINDOW_MIN, 120);
});

test("yesterday's late slot still counts just after midnight UTC", () => {
  const due = dueSlots(at("2026-12-01T00:05:00Z"), [["summary.yml", "23:30"]]);
  assert.equal(due.length, 1);
  assert.equal(due[0].slot.toISOString(), "2026-11-30T23:30:00.000Z");
});

function fakeGitHub(alreadyRan) {
  const calls = [];
  const f = async (url, init = {}) => {
    calls.push([init.method || "GET", url]);
    if (url.includes("/runs?")) {
      const wf = url.split("/workflows/")[1].split("/")[0];
      return { ok: true, status: 200, json: async () => ({ total_count: alreadyRan.includes(wf) ? 1 : 0 }) };
    }
    return { ok: true, status: 204 };
  };
  f.calls = calls;
  return f;
}

test("dispatches only workflows that have not run since their slot", async () => {
  const f = fakeGitHub(["telegram.yml"]);
  const r = await run(at("2026-11-30T03:45:00Z"), "tok", f);   // SEO 02:45, morning 03:00, telegram 03:30, facebook 02:15+03:15 due
  assert.deepEqual(r.started, ["seo-agent.yml@02:45", "morning.yml@03:00", "facebook.yml@03:15"]);  // latest facebook slot only
  assert.ok(r.skipped.some((s) => s.startsWith("telegram.yml@03:30")));   // GitHub's cron already ran it
  const posts = f.calls.filter(([m]) => m === "POST");
  assert.equal(posts.length, 3);
  assert.ok(posts.every(([, u]) => u.endsWith("/dispatches")));
});

test("without a token nothing is called", async () => {
  const f = fakeGitHub([]);
  const r = await run(at("2026-11-30T03:45:00Z"), "", f);
  assert.equal(r.status, "no token");
  assert.equal(f.calls.length, 0);
});
