/* Going Social Deals: sticky Telegram call-to-action (one shared file, added to pages by build_site.py).
 * - Fixed to the bottom, respects the safe-area inset, and pads <body> by its own height so nothing is covered.
 * - Dismissible for the browser session (sessionStorage; works without it, just not remembered).
 * - Hidden while a form field has focus, so it never sits over an input or the on-screen keyboard.
 * - On a product page (/p/) the bar carries that product's store button instead, and shows only while the page's own button is off screen.
 * - No countdowns, no urgency claims. Events go through window.gsTrack (track.js), with no personal data.
 */
(function () {
  var KEY = "gs_tg_cta_dismissed";
  try { if (sessionStorage.getItem(KEY) === "1" && !document.querySelector(".pd__cta")) return; } catch (e) {}
  if (document.getElementById("gs-tg")) return;

  function track(name) {
    try { if (window.gsTrack) window.gsTrack(name, { page: location.pathname }); } catch (e) {}
  }

  var css = ""
    + ".gs-tg{--tg-bg:#ffffff;--tg-text:#17131c;--tg-muted:#5d5866;--tg-line:#ebe6ef;--tg-ring:#c20073;"
    + "position:fixed;left:0;right:0;bottom:0;z-index:50;background:var(--tg-bg);color:var(--tg-text);"
    + "border-top:1px solid var(--tg-line);box-shadow:0 -6px 24px -12px rgba(23,19,28,.25);"
    + "padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px));font-family:\"Plus Jakarta Sans\",system-ui,-apple-system,\"Segoe UI\",Roboto,sans-serif}"
    + "@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .gs-tg{--tg-bg:#18151e;--tg-text:#f4f1f7;--tg-muted:#b3acbd;--tg-line:#2a2531;--tg-ring:#ff5cb4}}"
    + ":root[data-theme=dark] .gs-tg{--tg-bg:#18151e;--tg-text:#f4f1f7;--tg-muted:#b3acbd;--tg-line:#2a2531;--tg-ring:#ff5cb4}"
    + ".gs-tg[hidden]{display:none}"
    + ".gs-tg__in{max-width:1200px;margin:0 auto;display:flex;align-items:center;gap:12px}"
    + ".gs-tg__txt{flex:1;min-width:0;line-height:1.35}"
    + ".gs-tg__txt strong{display:block;font-size:15px;font-weight:700}"
    + ".gs-tg__txt span{display:block;font-size:13px;color:var(--tg-muted)}"
    + ".gs-tg__btn{flex:none;display:inline-flex;align-items:center;gap:6px;min-height:44px;padding:0 18px;border-radius:999px;"
    + "background:linear-gradient(100deg,#b8006e 0%,#7d2a85 50%,#10709f 100%);color:#fff;font-weight:700;font-size:14px;text-decoration:none;white-space:nowrap}"
    + ".gs-tg__btn svg{width:16px;height:16px}"
    + ".gs-tg__x{flex:none;width:44px;height:44px;margin-right:-8px;border:0;border-radius:999px;background:transparent;color:var(--tg-muted);"
    + "font:400 26px/1 system-ui,sans-serif;cursor:pointer}"
    + ".gs-tg__x:hover{color:var(--tg-text)}"
    + ".gs-tg__btn:focus-visible,.gs-tg__x:focus-visible{outline:3px solid var(--tg-ring);outline-offset:2px}"
    + "@media (max-width:520px){.gs-tg__txt span{display:none}.gs-tg__txt strong{font-size:14px}.gs-tg__btn{padding:0 14px}}"
    + ".gs-tg__txt small{display:block;font-size:12px;color:var(--tg-muted)}.gs-tg__one{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}"
    + "@media print{.gs-tg{display:none}}";
  var style = document.createElement("style");
  style.textContent = css;
  document.head.appendChild(style);

  var bar = document.createElement("aside");
  bar.id = "gs-tg";
  bar.className = "gs-tg";
  bar.setAttribute("aria-label", "Telegram updates");
  bar.innerHTML = '<div class="gs-tg__in">'
    + '<div class="gs-tg__txt"><strong>Get verified price drops on Telegram</strong>'
    + '<span>Useful deals, genuine price drops, and handpicked finds.</span></div>'
    + '<a class="gs-tg__btn" href="https://t.me/goingsocial" target="_blank" rel="noopener">'
    + '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.9 4.3 18.7 19.4c-.2 1-.9 1.3-1.7.8l-4.8-3.5-2.3 2.2c-.3.3-.5.5-1 .5l.3-4.9 8.9-8c.4-.3-.1-.5-.6-.2L6.5 13.2 1.8 11.7c-1-.3-1-1 .2-1.5L20.6 3c.9-.3 1.6.2 1.3 1.3Z"/></svg>'
    + 'Join Telegram</a>'
    + '<button type="button" class="gs-tg__x" aria-label="Dismiss Telegram banner">&times;</button>'
    + '</div>';

  // Product page: the next step is opening the store, so the bar repeats that one button.
  var buy = document.querySelector(".pd__cta a.gs-btn--primary[href]");
  var title = document.querySelector(".pd h1");
  var product = !!(buy && title);
  if (product) {
    bar.setAttribute("aria-label", "Open this product on the store");
    bar.innerHTML = '<div class="gs-tg__in"><div class="gs-tg__txt"><strong class="gs-tg__one"></strong>'
      + '<small>Affiliate link. The store handles delivery and returns.</small></div></div>';
    bar.querySelector("strong").textContent = title.textContent;
    var go = buy.cloneNode(true);
    go.removeAttribute("id");
    go.className = "gs-tg__btn";
    bar.firstChild.appendChild(go);
    bar.style.visibility = "hidden";
    if (window.IntersectionObserver) {
      new IntersectionObserver(function (en) { bar.style.visibility = en[en.length - 1].isIntersecting ? "hidden" : ""; }).observe(buy);
    } else { bar.style.visibility = ""; }
  }

  var body = document.body;
  var basePad = parseFloat(getComputedStyle(body).paddingBottom) || 0;
  // Padding stays while the bar is only hidden for a focused field, so the page never jumps.
  // --gs-cta-h lets the toast and back-to-top button sit above the bar (assets/site.css).
  function pad() {
    if (!bar.hidden && bar.isConnected) {
      body.style.paddingBottom = (basePad + bar.offsetHeight) + "px";
      document.documentElement.style.setProperty("--gs-cta-h", bar.offsetHeight + "px");
    }
  }
  body.appendChild(bar);
  pad();
  if (window.ResizeObserver) new ResizeObserver(pad).observe(bar); else window.addEventListener("resize", pad);
  if (!product) track("telegram_cta_impression");

  bar.querySelector(".gs-tg__btn").addEventListener("click", function () { track(product ? "product_bar_click" : "telegram_cta_click"); });
  if (!product) bar.querySelector(".gs-tg__x").addEventListener("click", function () {
    try { sessionStorage.setItem(KEY, "1"); } catch (e) {}
    track("telegram_cta_dismiss");
    bar.remove();
    body.style.paddingBottom = basePad + "px";
    document.documentElement.style.setProperty("--gs-cta-h", "0px");
  });

  function isField(el) { return el && /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) && el.type !== "radio" && el.type !== "checkbox"; }
  document.addEventListener("focusin", function (e) { if (isField(e.target) && bar.isConnected) { bar.hidden = true; } });
  document.addEventListener("focusout", function () {
    setTimeout(function () { if (bar.isConnected && !isField(document.activeElement)) { bar.hidden = false; } }, 0);
  });
})();
