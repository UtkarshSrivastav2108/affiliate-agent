/* Going Social Deals: analytics consent (Google Consent Mode v2, basic mode). Present only when GA4/GTM is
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
