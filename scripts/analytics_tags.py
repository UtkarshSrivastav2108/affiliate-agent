#!/usr/bin/env python3
"""Google Analytics 4 / Google Tag Manager with Consent Mode v2 (config-gated, idempotent).

Env at build time (.env or environment):
  GA4_MEASUREMENT_ID   G-XXXXXXX   (optional)
  GTM_CONTAINER_ID     GTM-XXXXXX  (optional)
  GA4_VIA              gtag | gtm  (default gtag). gtag: GA4 loads directly via gtag.js — then do NOT add a GA4
                       Configuration/Google tag for this ID inside GTM (double page_views). gtm: GA4 is configured
                       inside GTM only. GTM loads whenever GTM_CONTAINER_ID is set (for any other tags).
  GTM_NOSCRIPT         GTM's <noscript> iframe after <body>, on by default when GTM is set; 0 turns it off. Note:
                       it only runs for visitors without JavaScript, who cannot see the consent bar.
Nothing is rendered when no valid ID is set.

Consent (India DPDP notice + consent; Google Consent Mode v2 "basic"): an inline <head> script sets every consent
type to denied by default (analytics_storage, ad_storage, ad_user_data, ad_personalization). No Google script is
requested until the visitor taps Accept in the small bar from /consent.js (choice kept in localStorage "gs_consent";
"Decline" is remembered too). Accept grants analytics_storage only; ad_* stay denied (the site runs no ads).
track.js forwards the site's events to gtag/dataLayer only after consent.
"""
import html
import re
from pathlib import Path

GA_RE = re.compile(r"^G-[A-Z0-9]{4,15}$")
GTM_RE = re.compile(r"^GTM-[A-Z0-9]{4,12}$")
HEAD_START, HEAD_END = "<!-- GTAG:START -->", "<!-- GTAG:END -->"
NS_START, NS_END = "<!-- GTMNS:START -->", "<!-- GTMNS:END -->"


def config(env):
    """Validated config from an env getter: {"ga": str, "gtm": str, "via": "gtag"|"gtm", "noscript": bool} or None."""
    ga = (env("GA4_MEASUREMENT_ID") or "").strip().upper()
    gtm = (env("GTM_CONTAINER_ID") or "").strip().upper()
    ga = ga if GA_RE.match(ga) else ""
    gtm = gtm if GTM_RE.match(gtm) else ""
    if not ga and not gtm:
        return None
    via = (env("GA4_VIA") or "gtag").strip().lower()
    if via not in ("gtag", "gtm"):
        via = "gtag"
    # GA4 page views come from exactly ONE place: gtag.js directly (via=gtag, default) or a GA4 tag that the owner
    # configures inside GTM (via=gtm). GTM itself always loads when its id is set (for other tags).
    use_ga = ga if (via == "gtag" or not gtm) else ""
    if not use_ga:
        via = "gtm"
    return {"ga": use_ga, "gtm": gtm, "via": via,
            "noscript": bool(gtm) and (env("GTM_NOSCRIPT") or "1") != "0"}


def head_snippet(cfg):
    """Consent defaults first (before any Google tag), then the config object read by /consent.js."""
    import json
    # host: Google tags load only on the production site, never on deploy previews (deploy-preview--*.netlify.app)
    # or localhost, so test traffic never reaches GA4.
    import urllib.parse
    import site_layout
    host = urllib.parse.urlparse(site_layout.SITE_URL).hostname or ""
    payload = json.dumps({"via": cfg["via"], "ga": cfg["ga"], "gtm": cfg["gtm"], "host": host})
    return (f"{HEAD_START}\n<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments);}}"
            "gtag('consent','default',{analytics_storage:'denied',ad_storage:'denied',ad_user_data:'denied',"
            "ad_personalization:'denied',wait_for_update:500});"
            "try{if(localStorage.getItem('gs_consent')==='granted'){gtag('consent','update',{analytics_storage:'granted'});"
            "window.gsConsent='granted';}}catch(e){}"
            f"window.GS_ANALYTICS={payload};</script>\n"
            f'<script defer src="/consent.js"></script>\n{HEAD_END}')


def noscript_snippet(cfg):
    if not cfg.get("noscript") or not cfg.get("gtm"):
        return ""
    g = html.escape(cfg["gtm"])
    return (f'{NS_START}<noscript><iframe src="https://www.googletagmanager.com/ns.html?id={g}" height="0" width="0" '
            f'style="display:none;visibility:hidden" title="Google Tag Manager"></iframe></noscript>{NS_END}')


CONSENT_JS = r"""/* Going Social Deals: analytics consent (Google Consent Mode v2, basic mode). Present only when GA4/GTM is
 * configured. No Google script loads until "Accept"; the choice is kept in localStorage ("gs_consent").
 * Accept grants analytics_storage only (no ads on this site). Change it any time: privacy page -> "Change choice". */
(function () {
  var cfg = window.GS_ANALYTICS || {};
  if (!cfg.ga && !cfg.gtm) return;
  if (cfg.host && location.hostname !== cfg.host) return;  // production only: no tags or bar on previews/localhost
  var KEY = "gs_consent", loaded = false, bar = null;
  function get() { try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function put(v) { try { localStorage.setItem(KEY, v); } catch (e) {} }
  function gtag() { window.dataLayer = window.dataLayer || []; window.dataLayer.push(arguments); }
  function add(src) { var s = document.createElement("script"); s.async = true; s.src = src; document.head.appendChild(s); }
  function load() {
    if (loaded) return; loaded = true;
    window.dataLayer = window.dataLayer || [];
    if (cfg.ga) {  // GA4 directly (GA4_VIA=gtag): do NOT also add a GA4 Configuration tag inside GTM
      gtag("js", new Date()); gtag("config", cfg.ga);
      add("https://www.googletagmanager.com/gtag/js?id=" + encodeURIComponent(cfg.ga));
    }
    if (cfg.gtm) {  // GA4 data stream's Google tag container (GA4 config lives inside it) / GTM
      if (!cfg.ga) gtag("js", new Date());
      window.dataLayer.push({ "gtm.start": Date.now(), event: "gtm.js" });
      add("https://www.googletagmanager.com/gtm.js?id=" + encodeURIComponent(cfg.gtm));
    }
  }
  function hide() { if (bar) { bar.remove(); bar = null; } }
  function decide(ok) {
    put(ok ? "granted" : "denied"); window.gsConsent = ok ? "granted" : "denied";
    if (ok) { gtag("consent", "update", { analytics_storage: "granted" }); load(); }
    hide();
  }
  window.gsConsentReset = function () { try { localStorage.removeItem(KEY); } catch (e) {} location.reload(); };
  var c = get();
  if (c === "granted") { window.gsConsent = "granted"; load(); return; }
  if (c === "denied") { window.gsConsent = "denied"; return; }
  function show() {
    if (document.getElementById("gs-consent")) return;
    var st = document.createElement("style");
    st.textContent = "#gs-consent{position:fixed;left:16px;bottom:calc(var(--gs-cta-h,0px) + 16px + env(safe-area-inset-bottom,0px));" +
      "z-index:70;max-width:min(380px,calc(100vw - 32px));background:var(--c-surface,#fff);color:var(--c-text,#17131c);" +
      "border:1px solid var(--c-border,#e6e1ea);border-radius:14px;box-shadow:0 10px 30px rgba(0,0,0,.18);padding:14px 16px;font-size:14px;line-height:1.45}" +
      "#gs-consent p{margin:0 0 10px}#gs-consent a{color:var(--c-accent,#c2006f)}" +
      "#gs-consent .gs-c-row{display:flex;gap:8px;justify-content:flex-end}" +
      "#gs-consent button{min-height:44px;padding:0 16px;border-radius:999px;font:inherit;font-weight:600;cursor:pointer;" +
      "border:1px solid var(--c-border-strong,#cfc8d6);background:transparent;color:inherit}" +
      "#gs-consent button[data-c=ok]{background:var(--c-text,#17131c);color:var(--c-bg,#fff);border-color:transparent}" +
      "#gs-consent button:focus-visible{outline:3px solid var(--c-focus,#2563eb);outline-offset:2px}" +
      "@media (max-width:520px){#gs-consent{left:12px;right:12px;max-width:none}}";
    document.head.appendChild(st);
    bar = document.createElement("div");
    bar.id = "gs-consent"; bar.setAttribute("role", "region"); bar.setAttribute("aria-label", "Analytics consent");
    bar.innerHTML = '<p>We use Google Analytics to see which pages help shoppers. It runs only if you allow it. ' +
      '<a href="/privacy.html#analytics">Privacy policy</a></p><div class="gs-c-row">' +
      '<button type="button" data-c="no">Decline</button><button type="button" data-c="ok">Accept</button></div>';
    bar.addEventListener("click", function (e) {
      var b = e.target.closest ? e.target.closest("button") : null;
      if (b) decide(b.getAttribute("data-c") === "ok");
    });
    document.body.appendChild(bar);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", show); else show();
})();
"""


def inject(site, cfg):
    """Strip old blocks, then add head + optional noscript blocks when cfg is set. Writes/removes /consent.js.
    Returns the number of pages carrying the Google tag block."""
    site = Path(site)
    n = 0
    head = head_snippet(cfg) if cfg else ""
    ns = noscript_snippet(cfg) if cfg else ""
    for f in site.rglob("*.html"):
        if f.name.startswith("google"):
            continue
        text = f.read_text(encoding="utf-8")
        if re.match(r"\s*<!doctype html>\s*<html[^>]*⚡", text[:400], re.I):
            continue  # AMP Web Stories allow no custom scripts (scripts/web_stories.py)
        new = re.sub(re.escape(HEAD_START) + r".*?" + re.escape(HEAD_END) + r"\n?", "", text, flags=re.S)
        new = re.sub(re.escape(NS_START) + r".*?" + re.escape(NS_END) + r"\n?", "", new, flags=re.S)
        if head and "<head>" in new:
            m = re.search(r"<meta\s+charset=[^>]*>", new[: new.find("</head>") if "</head>" in new else None], re.I)
            at = m.end() if m else new.index("<head>") + len("<head>")
            new = new[:at] + "\n" + head + new[at:]  # right after <meta charset>, before any other script
            n += 1
        if ns:
            new = re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + "\n" + ns, new, count=1)
        if new != text:
            f.write_text(new, encoding="utf-8")
    js = site / "consent.js"
    if cfg:
        if not js.exists() or js.read_text() != CONSENT_JS:
            js.write_text(CONSENT_JS)
    elif js.exists():
        js.unlink()
    return n
