/* Going Social Deals: outbound affiliate click events.
 * Sends an "outbound" event (store, product id, category, page, source) to Umami if its
 * script is on the page (configured via ANALYTICS_UMAMI_WEBSITE_ID at build time).
 * Without Umami this file does nothing. No cookies, no personal data.
 */
(function () {
  var STORES = { "amazon.in": "amazon", "wishlink.com": "wishlink", "ekaro.in": "earnkaro", "fktr.in": "earnkaro", "myntr.it": "earnkaro", "linkredirect.in": "earnkaro",
    "linksredirect.com": "cuelinks", "flipkart.com": "flipkart", "meesho.com": "meesho" };
  function storeOf(host) {
    for (var k in STORES) { if (host === k || host.slice(-k.length - 1) === "." + k) return STORES[k]; }
    return null;
  }
  function source() {
    try {
      var q = new URLSearchParams(location.search);
      var s = q.get("utm_source");
      if (s) { sessionStorage.setItem("gs_src", s); return s; }
      return sessionStorage.getItem("gs_src") || (document.referrer ? new URL(document.referrer).hostname : "direct");
    } catch (e) { return "unknown"; }
  }
  var src = source();
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("a[href]") : null;
    if (!a) return;
    var url;
    try { url = new URL(a.href); } catch (e) { return; }
    var store = storeOf(url.hostname);
    if (!store) return;
    var m = url.pathname.match(/\/dp\/([A-Z0-9]{10})/);
    var card = a.closest("article, section[data-cat]");
    var cat = card ? (card.getAttribute("data-cat") ||
      ((card.querySelector(".tag, .pick-top span:last-child") || {}).textContent || "")) : "";
    var data = { store: store, product: m ? m[1] : url.pathname.slice(0, 60),
      category: cat.trim().slice(0, 40), page: location.pathname, source: src };
    if (window.umami && typeof window.umami.track === "function") {
      try { window.umami.track("outbound", data); } catch (e) {}
    }
  }, true);
})();
