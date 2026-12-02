// Backup scheduler (Netlify Scheduled Function, free tier): GitHub's own cron did not fire for this new repo on
// 29 Nov 2026, so every 10 minutes this checks the job slots below and starts a GitHub workflow (workflow_dispatch)
// only when that workflow has NOT run since its slot time — if GitHub's cron already ran it, nothing happens.
// Token: GH_DISPATCH_TOKEN (fine-grained PAT, this repo only, "Actions: read and write"), set by the owner with
// `python3 scripts/set_key.py GH_DISPATCH_TOKEN`; scripts/netlify_env.py copies it into the site's function env on
// each deploy. Without the token this function does nothing. Times are UTC and MUST match .github/workflows crons
// (tests/test_dispatch_schedule.py checks that).

export const config = { schedule: "*/10 * * * *" };

export const REPO = "UtkarshSrivastav2108/affiliate-agent";
export const SLOTS = [            // [workflow file, "HH:MM" UTC]   (IST = UTC + 5:30)
  ["coupons.yml", "00:30"],       // 06:00 IST coupon refresh
  ["seo-agent.yml", "02:45"],     // 08:15 IST SEO agent run 1
  ["morning.yml", "03:00"],       // 08:30 IST morning run
  ["telegram.yml", "03:30"],      // 09:00 IST
  ["telegram.yml", "07:30"],      // 13:00 IST
  ["seo-agent.yml", "08:45"],     // 14:15 IST SEO agent run 2
  ["telegram.yml", "11:30"],      // 17:00 IST
  ["telegram.yml", "15:30"],      // 21:00 IST
  ["summary.yml", "16:00"],       // 21:30 IST evening run
  ["blogger.yml", "01:00"],       // 06:30 IST Blogger articles
  ["blogger.yml", "07:00"],       // 12:30 IST Blogger articles
  ["blogger.yml", "13:00"],       // 18:30 IST Blogger articles
  ["facebook.yml", "02:15"],     // 07:45 IST Facebook posts
  ["facebook.yml", "03:15"],     // 08:45 IST Facebook posts
  ["facebook.yml", "04:15"],     // 09:45 IST Facebook posts
  ["facebook.yml", "05:15"],     // 10:45 IST Facebook posts
  ["facebook.yml", "06:15"],     // 11:45 IST Facebook posts
  ["facebook.yml", "07:15"],     // 12:45 IST Facebook posts
  ["facebook.yml", "08:15"],     // 13:45 IST Facebook posts
  ["facebook.yml", "09:15"],     // 14:45 IST Facebook posts
  ["facebook.yml", "10:15"],     // 15:45 IST Facebook posts
  ["facebook.yml", "11:15"],     // 16:45 IST Facebook posts
  ["facebook.yml", "12:15"],     // 17:45 IST Facebook posts
  ["facebook.yml", "13:15"],     // 18:45 IST Facebook posts
  ["facebook.yml", "14:15"],     // 19:45 IST Facebook posts
  ["facebook.yml", "15:15"],     // 20:45 IST Facebook posts
  ["facebook.yml", "16:15"],     // 21:45 IST Facebook posts
  ["facebook.yml", "17:15"],     // 22:45 IST Facebook posts
  ["facebook.yml", "18:15"],     // 23:45 IST Facebook posts
];
export const GRACE_MIN = 10;     // give GitHub's own cron a head start
export const WINDOW_MIN = 120;   // catch up on a slot for up to 2 h

export function dueSlots(now, slots = SLOTS) {
  const out = [];
  for (const [wf, hm] of slots) {
    const [h, m] = hm.split(":").map(Number);
    for (const dayOffset of [0, -1]) {              // a slot just before midnight UTC is still "today's"
      const t = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate() + dayOffset, h, m));
      const age = (now - t) / 60000;
      if (age >= GRACE_MIN && age < WINDOW_MIN) out.push({ wf, slot: t });
    }
  }
  // hourly workflows (facebook.yml) can have two slots inside the window: start only the latest one per workflow
  const latest = new Map();
  for (const s of out) if (!latest.has(s.wf) || s.slot > latest.get(s.wf).slot) latest.set(s.wf, s);
  return [...latest.values()];
}

async function gh(path, token, init = {}, fetchImpl = fetch) {
  return fetchImpl(`https://api.github.com/repos/${REPO}${path}`, {
    ...init,
    headers: { Authorization: `Bearer ${token}`, Accept: "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "goingsocial-dispatch", ...(init.headers || {}) },
  });
}

export async function run(now = new Date(), token, fetchImpl = fetch) {
  if (!token) return { status: "no token", started: [], skipped: [] };
  const started = [], skipped = [], errors = [];
  for (const { wf, slot } of dueSlots(now)) {
    try {
      const since = new Date(slot.getTime() - 60000).toISOString().replace(/\.\d{3}Z$/, "Z");
      const r = await gh(`/actions/workflows/${wf}/runs?created=%3E%3D${since}&per_page=1`, token, {}, fetchImpl);
      if (!r.ok) { errors.push(`${wf}: runs ${r.status}`); continue; }
      const j = await r.json();
      if ((j.total_count || 0) > 0) { skipped.push(`${wf}@${slot.toISOString().slice(11, 16)} already ran`); continue; }
      const d = await gh(`/actions/workflows/${wf}/dispatches`, token,
                         { method: "POST", body: JSON.stringify({ ref: "main" }), headers: { "Content-Type": "application/json" } }, fetchImpl);
      if (d.status === 204) started.push(`${wf}@${slot.toISOString().slice(11, 16)}`);
      else errors.push(`${wf}: dispatch ${d.status}`);
    } catch (e) {
      errors.push(`${wf}: ${String(e).slice(0, 80)}`);
    }
  }
  return { status: errors.length ? "partial" : "ok", started, skipped, errors };
}

export default async () => {
  const token = (globalThis.Netlify && Netlify.env.get("GH_DISPATCH_TOKEN")) || process.env.GH_DISPATCH_TOKEN || "";
  const result = await run(new Date(), token);
  console.log(JSON.stringify(result));
  return new Response(JSON.stringify(result), { headers: { "Content-Type": "application/json" } });
};
