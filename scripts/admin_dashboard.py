#!/usr/bin/env python3
"""Private admin dashboard, served from the public static site but unreadable without the owner's login.

- URL: /zz-<ADMIN_DASH_PATH>/ (never linked, not in the sitemap, noindex; deals-site/zz-*/ is git-ignored so the path
  is not published in the public repo).
- Login: username + password (ADMIN_DASH_USER / ADMIN_DASH_PASSWORD, set with scripts/set_key.py). The dashboard HTML
  is encrypted at build time (AES-256-GCM, PBKDF2-SHA256 310k iterations over "user:password", via node:crypto);
  the page only holds ciphertext. Wrong login = nothing to read. A strong password (>= 12 chars) is required.
- Data: live coupons, network status, the latest coupon refresh report, and conversions (sales vs commission by
  status) from data/private/conversions.json plus the Admitad statistics API when credentials exist.
Skips (and removes any old dashboard) when the login or path is not configured.
"""
import datetime as dt
import html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402

PATH_RE = re.compile(r"^[a-z0-9-]{12,64}$")
MIN_PASSWORD = 12


def config(env=gs.env):
    path, user, pw = env("ADMIN_DASH_PATH").strip(), env("ADMIN_DASH_USER").strip(), env("ADMIN_DASH_PASSWORD")
    if not (PATH_RE.match(path) and user and len(pw or "") >= MIN_PASSWORD):
        return None
    return path, user, pw


def gather(today=None):
    """Everything the owner wants to see; numbers only from real sources."""
    import coupons_lib as cl
    import coupon_report as cr
    import conversions_import as ci
    today = today or dt.date.today()
    db = cl.load()
    convs = list(ci.load_store().get("items", []))
    notes = []
    try:  # live network conversions (Admitad statistics API) when configured
        import affiliate_networks as nets
        ad = nets.get("admitad")
        start = (today - dt.timedelta(days=90)).isoformat()
        seen = {(c.get("network"), c.get("transaction_id")) for c in convs}
        for c in ad.get_conversions(start, today.isoformat()):
            if (c["network"], c["transaction_id"]) not in seen:
                convs.append(c)
        notes.append("Admitad conversions: live from the Admitad API (last 90 days).")
    except Exception as e:  # noqa: BLE001
        notes.append(f"Admitad conversions unavailable: {str(e)[:120]}")
    start, end = cr.date_range("30d", today=today)
    rep = cr.build(db, convs, start, end)
    md = cr.render_md(rep, db, start, end, "")
    live = cl.live_coupons(db, today)
    rpt = sorted((gs.ROOT / "reports" / "coupons").glob("*.md"))
    grw = sorted((gs.ROOT / "reports" / "growth").glob("*.md"))
    pubs = gs.load_json(gs.DATA / "coupons" / "publications.json", {}).get("items", [])[-20:]
    try:  # video pipeline section (Hindi labels for the owner)
        import video_pipeline
        video = video_pipeline.stats(today, days=7)
    except Exception as e:  # noqa: BLE001
        video = {"error": str(e)[:160]}
    try:  # SEO & analytics health (real numbers or "Not connected" / "No data available")
        import seo_health
        seo = seo_health.section_html(seo_health.gather())
    except Exception as e:  # noqa: BLE001
        seo = f"<h2>SEO &amp; analytics health</h2><p class=\"m\">No data available ({html.escape(str(e)[:160])})</p>"
    return {"seo": seo, "video": video, "md": md, "live": live, "db": db, "notes": notes, "refresh": rpt[-1].read_text() if rpt else "",
            "growth": grw[-1].read_text() if grw else "", "pubs": pubs, "today": today.isoformat()}


def render(g):
    e = html.escape
    rows = "".join(f"<tr><td>{e(c.get('brand',''))}</td><td>{e(c.get('title',''))}</td><td><code>{e(c.get('code') or '—')}</code></td>"
                   f"<td>{e(c.get('expiry_date') or 'unknown')}</td><td>{e(c.get('network',''))}</td></tr>" for c in g["live"])
    nets_rows = "".join(f"<tr><td>{e(n['name'])}</td><td>{e(n.get('api_status') or '')}</td><td>{e(str(n.get('last_sync') or '—'))}</td>"
                        f"<td>{e(str(n.get('last_error') or ''))[:120]}</td></tr>" for n in g["db"]["networks"])
    camps = g["db"]["campaigns"]
    pub_rows = "".join(f"<tr><td>{e(str(p.get('published_at',''))[:16])}</td><td>{e(p.get('platform',''))}</td><td>{e(p.get('coupon_id',''))}</td>"
                       f"<td>{e(p.get('status',''))}</td><td>{e(str(p.get('url') or p.get('error') or ''))[:120]}</td></tr>"
                       for p in reversed(g.get("pubs", [])))
    pre = lambda t: f"<pre>{e(t)}</pre>"
    return f"""<h1>Going Social Deals — admin</h1><p class="m">Built {e(g['today'])} · private, encrypted page</p>
<h2>Revenue (last 30 days)</h2>{pre(g['md'])}<p class="m">{e(' '.join(g['notes']))}</p>
<p class="m">Amazon Associates: see Associates Central → Reports (per tracking ID: goingsocialweb-21, goingsocialtg-21, goingsocialyt-21).</p>
<h2>Live coupons ({len(g['live'])})</h2><table><tr><th>Brand</th><th>Offer</th><th>Code</th><th>Expires</th><th>Network</th></tr>{rows}</table>
<h2>Programs</h2><p>{sum(1 for c in camps if c.get('status')=='active')} approved · {sum(1 for c in camps if c.get('status')=='pending')} pending · {sum(1 for c in camps if c.get('status')=='excluded')} excluded (not India)</p>
<h2>Networks</h2><table><tr><th>Network</th><th>API</th><th>Last sync</th><th>Last error</th></tr>{nets_rows}</table>
<h2>Latest coupon refresh</h2>{pre(g['refresh'])}
<h2>Distribution (last 20 publications)</h2><table><tr><th>When</th><th>Platform</th><th>Coupon</th><th>Status</th><th>Link / error</th></tr>{pub_rows}</table>
{g.get('seo', '')}
<h2>Growth report</h2>{pre(g.get('growth', ''))}
{video_section(g.get('video') or {})}"""


VIDEO_LABELS = [("considered", "कुल उत्पाद खोजे गए"), ("processed", "प्रोसेस हुए उत्पाद"), ("videos", "वीडियो बने"),
                ("hindi", "हिंदी वीडियो"), ("english", "अंग्रेज़ी वीडियो"), ("published", "प्रकाशित"), ("skipped", "छोड़े गए"),
                ("image_failures", "इमेज की समस्या"), ("voice_failures", "आवाज़ की समस्या"), ("publish_failures", "प्रकाशन में विफल")]
SOURCE_LABELS = {"owner": "आपकी अपनी फोटो/वीडियो", "brand": "ब्रांड की अनुमति वाली इमेज", "openverse": "मिलती-जुलती इमेज (Openverse)"}


def video_section(v):
    """Monitoring only (the pipeline is fully autonomous; nothing here needs an action)."""
    e = html.escape
    if not v or v.get("error"):
        return f'<h2 lang="hi">वीडियो</h2><p class="m">डेटा उपलब्ध नहीं {e(v.get("error", "") if v else "")}</p>'
    rows = "".join(f"<tr><td>{lab}</td><td>{e(str(v.get(k, 0)))}</td></tr>" for k, lab in VIDEO_LABELS)
    reasons = "".join(f"<li>{e(k)}: {n}</li>" for k, n in sorted((v.get("reasons") or {}).items(), key=lambda x: -x[1])) or "<li>—</li>"
    src = ", ".join(f"{e(SOURCE_LABELS.get(k, str(k)))}: {n}" for k, n in (v.get("sources") or {}).items()) or "—"
    audio = f"औसत आवाज़ {v['mean_volume']} dB" if v.get("mean_volume") is not None else "—"
    auth = "".join(f"<li>{e(a)}</li>" for a in v.get("auth_problems") or []) or "<li>कोई नहीं</li>"
    plat = "".join(f"<li>{e(str(k))}: {e(', '.join(f'{a} {b}' for a, b in st.items()))}</li>" for k, st in (v.get("platform") or {}).items()) or "<li>—</li>"
    money = (f"{v['clicks']:.0f} क्लिक · ₹{v['commission']:.0f} कमीशन" if v.get("clicks") is not None else "डेटा अभी उपलब्ध नहीं")
    return (f'<section lang="hi"><h2>वीडियो (पिछले 7 दिन: {e(v.get("from", ""))} – {e(v.get("to", ""))}) · सिर्फ़ निगरानी</h2>'
            f"<table><tr><th>मापदंड</th><th>संख्या</th></tr>{rows}</table>"
            f"<p><b>छोड़ने के कारण</b></p><ul>{reasons}</ul><p><b>बाहरी अनुमति (auth) की समस्या</b></p><ul>{auth}</ul>"
            f"<p><b>इमेज स्रोत:</b> {src}</p><p><b>ऑडियो जाँच:</b> {audio}</p>"
            f"<p><b>प्लेटफ़ॉर्म स्थिति</b></p><ul>{plat}</ul><p><b>क्लिक/कमीशन:</b> {money}</p></section>")


SHELL = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer"><title>Sign in</title>
<style>body{font:15px/1.5 system-ui,sans-serif;margin:0;background:#111;color:#eee}main{max-width:1000px;margin:0 auto;padding:24px}
form{max-width:340px;margin:12vh auto;display:grid;gap:10px}input,button{font:inherit;padding:10px 12px;border-radius:10px;border:1px solid #444;background:#1c1c1c;color:#eee}
button{background:#b0006a;border:0;font-weight:700;cursor:pointer}.err{color:#ff8080;min-height:1.5em}table{border-collapse:collapse;width:100%;margin:8px 0 20px}
td,th{border:1px solid #333;padding:6px 8px;text-align:left;vertical-align:top}pre{white-space:pre-wrap;background:#1a1a1a;padding:12px;border-radius:8px}.m{color:#aaa}</style></head>
<body><main id="app"><form id="f" autocomplete="on"><h1>Sign in</h1>
<input id="u" name="username" autocomplete="username" placeholder="Username" required>
<input id="p" name="password" type="password" autocomplete="current-password" placeholder="Password" required>
<button>Open dashboard</button><p class="err" id="e"></p></form></main>
<script>
const B=__BLOB__;
const b64=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
document.getElementById('f').addEventListener('submit',async ev=>{ev.preventDefault();const e=document.getElementById('e');e.textContent='Checking…';
try{const secret=new TextEncoder().encode(document.getElementById('u').value.trim()+':'+document.getElementById('p').value);
const base=await crypto.subtle.importKey('raw',secret,'PBKDF2',false,['deriveKey']);
const key=await crypto.subtle.deriveKey({name:'PBKDF2',salt:b64(B.salt),iterations:B.iter,hash:'SHA-256'},base,{name:'AES-GCM',length:256},false,['decrypt']);
const pt=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64(B.iv)},key,b64(B.data));
document.getElementById('app').innerHTML=new TextDecoder().decode(pt);}catch(_){e.textContent='Wrong username or password.';}});
</script></body></html>"""


def encrypt(plaintext, secret, node=None):
    node = node or gs.tool_path("node") or "node"
    r = subprocess.run([node, str(gs.ROOT / "scripts" / "encrypt_page.mjs")], input=json.dumps({"plaintext": plaintext, "secret": secret}),
                       capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("encryption failed (node): " + r.stderr[-200:])
    return json.loads(r.stdout)


def write(site=None, env=gs.env, today=None):
    site = Path(site or gs.ROOT / "deals-site")
    cfg = config(env)
    for old in site.glob("zz-*/"):
        if old.is_dir() and (not cfg or old.name != f"zz-{cfg[0]}"):
            shutil.rmtree(old)  # path changed or dashboard switched off: remove the old copy
    if not cfg:
        return "admin dashboard: off (ADMIN_DASH_PATH / ADMIN_DASH_USER / ADMIN_DASH_PASSWORD not set or password < 12 chars)"
    path, user, pw = cfg
    blob = encrypt(render(gather(today)), f"{user}:{pw}")
    out = site / f"zz-{path}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(SHELL.replace("__BLOB__", json.dumps(blob)))
    return f"admin dashboard: written (encrypted) to /zz-<private path>/"


if __name__ == "__main__":
    print(write())
