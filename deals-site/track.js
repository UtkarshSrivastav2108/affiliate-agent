/* Going Social Deals: privacy-friendly events.
 * window.gsTrack(name, data) sends a named event to Umami if its script is on the page (configured via
 * ANALYTICS_UMAMI_WEBSITE_ID at build time), and — only after the visitor accepts analytics in the consent bar —
 * to GA4 (gtag) and/or Google Tag Manager's dataLayer with the same name and params (GA4_MEASUREMENT_ID /
 * GTM_CONTAINER_ID at build time; scripts/analytics_tags.py). No personal data: only event names, page paths,
 * store/product ids, categories, offer ids, the traffic source, and counts (search sends query LENGTH, never text).
 * Every event carries page, channel ("instagram" on /ig.html, else "web"), source and, for tagged visits, utm_medium and
 * utm_campaign (kept for the tab session). A store click also carries the product id.
 * GA4 key event to mark in the GA4 UI: affiliate_click.
 *
 * GA4 receives standard/recommended names (one GA4 event per site event; Umami keeps the site names below):
 *   affiliate_outbound_clicked -> affiliate_click  (item_id, merchant, affiliate_network, affiliate_tag, link_placement,
 *                                                   item_category, page_location; /go/<coupon> links included)
 *   product_detail_viewed      -> view_item        (items[]: item_id, item_category)
 *   product_card_clicked, search_result_clicked -> select_item (items[], item_list_name)
 *   search_used                -> search           (search_length + result count; never the search text)
 *   category_viewed            -> view_category    (category page load: body[data-view-category])
 *   coupon_view (coupons.js)   -> view_deal        (sent by coupons.js)
 * Google tags run only on the production host (GS_ANALYTICS.host), never on deploy previews or localhost.
 *
 * Events (exactly one event per store click: affiliate_outbound_clicked, sent here; site.js never sends it):
 *   affiliate_outbound_clicked  any click to a store/affiliate host (store, product, category, placement, source;
 *                               alias: "outbound", the name used before 29 Nov 2026). A click is not a purchase:
 *                               the store's own affiliate reports are the source of truth for orders.
 *   search_used, search_result_clicked, filter_applied, sort_changed, product_card_clicked, product_detail_viewed,
 *   wishlist_added, collection_clicked, theme_toggle            (site.js; counts and ids only, never search text)
 *   newsletter_signup_submit, push_optin_shown / _dismissed / _subscribed   (only when those features are configured)
 *   telegram_cta_impression     sticky Telegram bar shown            (cta.js)
 *   telegram_cta_click          "Join Telegram" in the bar tapped     (cta.js)
 *   telegram_cta_dismiss        bar dismissed for the session         (cta.js)
 *   app_play_click              link to one of our Android apps on Google Play (app id, placement); separate from shop clicks
 *   under299_product_click      "View Deal" on /under-299.html        (data-track attributes)
 *   under299_share              share button used (method: web-share | copy)
 *   bank_offer_calculator_use   calculator used (tool, store, amount band; never the exact amount)
 *   bank_offer_affiliate_click  card-offer affiliate link tapped (offer id, bank)
 */
(function () {
  var STORES = { "amazon.in": "amazon", "wishlink.com": "wishlink", "ekaro.in": "earnkaro", "fktr.in": "earnkaro", "myntr.it": "earnkaro", "linkredirect.in": "earnkaro",
    "linksredirect.com": "cuelinks", "flipkart.com": "flipkart", "meesho.com": "meesho" };
  var ALLOWED = { affiliate_outbound_clicked: 1, telegram_cta_impression: 1, telegram_cta_click: 1, telegram_cta_dismiss: 1,
    under299_product_click: 1, under299_share: 1, bank_offer_calculator_use: 1, bank_offer_affiliate_click: 1,
    search_used: 1, search_result_clicked: 1, filter_applied: 1, sort_changed: 1, product_card_clicked: 1,
    product_detail_viewed: 1, wishlist_added: 1, collection_clicked: 1, theme_toggle: 1, ig_landing_view: 1, ig_category_click: 1, app_play_click: 1,
    newsletter_signup_submit: 1, push_optin_shown: 1, push_optin_dismissed: 1, push_optin_subscribed: 1, category_viewed: 1 };
  var GA_NAME = { affiliate_outbound_clicked: "affiliate_click", product_detail_viewed: "view_item",
    product_card_clicked: "select_item", search_result_clicked: "select_item", search_used: "search",
    category_viewed: "view_category" };
  var NETWORK = { amazon: "amazon_associates", earnkaro: "earnkaro", cuelinks: "cuelinks", wishlink: "wishlink",
    flipkart: "direct", meesho: "direct" };
  function gaParams(name, p) {
    var out = {}, k;
    for (k in p) out[k] = p[k];
    out.page_location = p.page;
    if (name === "affiliate_outbound_clicked") {
      out.item_id = p.product; out.merchant = p.store; out.affiliate_network = p.network || NETWORK[p.store] || "other";
      out.link_placement = p.placement || ""; out.item_category = p.category || "";
      if (p.tag) out.affiliate_tag = p.tag;
    } else if (GA_NAME[name] === "view_item" || GA_NAME[name] === "select_item") {
      out.items = [{ item_id: p.product || "", item_category: p.category || "",
        item_list_name: p.placement || (name === "search_result_clicked" ? "search" : "") }];
      out.item_list_name = out.items[0].item_list_name;
    } else if (name === "search_used") {
      out.search_length = p.length;
    }
    return out;
  }
  function productionHost(g) { return !g.host || location.hostname === g.host; }
  function storeOf(host) {
    for (var k in STORES) { if (host === k || host.slice(-k.length - 1) === "." + k) return STORES[k]; }
    return null;
  }
  // Where the visit came from. A tagged link (utm_source/medium/campaign) sets all three for the whole tab session, so
  // they are still known when the visitor opens a product two pages later. Without tags: the site that sent the visitor.
  function label(v) { v = String(v || ""); return v.indexOf("@") >= 0 ? "" : v.replace(/[^\w.~-]+/g, "_").slice(0, 60); }
  function visit() {
    var v = { source: "", medium: "", campaign: "" };
    try {
      var q = new URLSearchParams(location.search), ref = "";
      v = { source: label(q.get("utm_source")), medium: label(q.get("utm_medium")), campaign: label(q.get("utm_campaign")) };
      if (!v.source) {
        try { ref = document.referrer ? new URL(document.referrer).hostname : ""; } catch (e) {}
        v = { source: ref && ref !== location.hostname ? ref : "direct", medium: "", campaign: "" };
        var old = JSON.parse(sessionStorage.getItem("gs_visit") || "null");
        if (old && old.source) return old;
      }
      sessionStorage.setItem("gs_visit", JSON.stringify(v));
    } catch (e) { v.source = v.source || "unknown"; }
    return v;
  }
  var from = visit();
  // The page's own channel = the Amazon tracking ID its links carry: ig.html is the Instagram page, the rest is web.
  function channel() { return document.body && document.body.hasAttribute("data-ig-landing") ? "instagram" : "web"; }
  function clean(data) {
    var out = { page: location.pathname, channel: channel(), source: from.source };
    if (from.medium) out.utm_medium = from.medium;
    if (from.campaign) out.utm_campaign = from.campaign;
    for (var k in data || {}) {
      var v = data[k];
      if (typeof v === "number" || typeof v === "boolean") out[k] = v;
      else if (v != null) out[k] = String(v).slice(0, 60);
    }
    return out;
  }
  // Google (GA4 via gtag and/or GTM): same event names and the same cleaned params, ONLY after the visitor accepted
  // analytics in the consent bar (window.gsConsent === "granted", set by the <head> snippet / consent.js).
  function toGoogle(name, params) {
    var g = window.GS_ANALYTICS;
    if (!g || window.gsConsent !== "granted" || !productionHost(g)) return;
    var gname = GA_NAME[name] || name;
    params = gaParams(name, params);
    try {
      // GA4 receives each event exactly once, via gtag('event') (direct gtag.js or the Google tag container).
      if (typeof window.gtag === "function") window.gtag("event", gname, params);
      // For future GTM triggers: a prefixed copy ("gs_" + name) that GA4 ignores unless a GTM trigger forwards it.
      if (g.gtm) {
        window.dataLayer = window.dataLayer || [];
        var o = { event: "gs_" + gname };
        for (var k in params) o[k] = params[k];
        window.dataLayer.push(o);
      }
    } catch (e) {}
  }
  window.gsTrack = function (name, data) {
    if (!ALLOWED[name]) return;
    var params = clean(data);
    if (window.umami && typeof window.umami.track === "function") {
      try { window.umami.track(name, params); } catch (e) {}
    }
    toGoogle(name, params);
  };
  document.addEventListener("click", function (ev) {
    var a = ev.target.closest ? ev.target.closest("a[href]") : null;
    if (!a) return;
    var named = a.getAttribute("data-track");
    if (named === "under299_product_click") {
      window.gsTrack(named, { product: a.getAttribute("data-product"), retailer: a.getAttribute("data-retailer"),
        category: a.getAttribute("data-category") });
    }
    if (a.hasAttribute("data-offer")) {
      window.gsTrack("bank_offer_affiliate_click", { offer: a.getAttribute("data-offer"), bank: a.getAttribute("data-bank") });
    }
    var url;
    try { url = new URL(a.href); } catch (e) { return; }
    if (url.hostname === "play.google.com" && url.searchParams.get("id")) {   // our own app, never counted as a shop click
      var spot = a.closest("[data-placement]");
      window.gsTrack("app_play_click", { app: url.searchParams.get("id"), placement: spot ? spot.getAttribute("data-placement") : "" });
      return;
    }
    var store = storeOf(url.hostname), network = "", goCard = null;
    if (!store && url.hostname === location.hostname && /^\/go\/[A-Za-z0-9_-]+$/.test(url.pathname)) {
      // our coupon redirect (/go/<coupon-id> -> affiliate network): a store click too
      goCard = a.closest(".cpn");
      store = (goCard && goCard.getAttribute("data-brand")) || "coupon";
      network = (goCard && goCard.getAttribute("data-network")) || "admitad";
    }
    if (!store) return;
    var m = url.pathname.match(/\/dp\/([A-Z0-9]{10})/);
    var card = a.closest("article, section[data-cat], .pd");
    var cat = card ? (card.getAttribute("data-category") || card.getAttribute("data-cat") ||
      ((card.querySelector(".tag, .pick-top span:last-child") || {}).textContent || "")) : (document.body.getAttribute("data-category") || "");
    var place = a.closest("[data-placement]");
    var keyed = a.closest("[data-key]");   // Wishlink/network links have no ASIN in the URL: use the product they sit on
    var tag = url.searchParams ? (url.searchParams.get("tag") || "") : "";
    window.gsTrack("affiliate_outbound_clicked", { store: store, product: goCard ? ("coupon:" + goCard.getAttribute("data-cpn")) : (m ? m[1] : (keyed && keyed.getAttribute("data-key")) || url.pathname.slice(0, 60)),
      category: cat.trim().slice(0, 40), network: network, tag: tag,
      placement: place ? place.getAttribute("data-placement") : (goCard ? "coupon" : (document.body.getAttribute("data-product") ? "detail" : "")), alias: "outbound" });
  }, true);
  // events site.js queued before this file loaded (e.g. product_detail_viewed on product pages)
  try { (window.gsQ || []).splice(0).forEach(function (x) { window.gsTrack(x[0], x[1]); }); } catch (e) {}
  // category page view (body[data-view-category], set by build_site on category pages)
  try {
    var vc = document.body && document.body.getAttribute("data-view-category");
    if (vc) window.gsTrack("category_viewed", { category: vc });
  } catch (e) {}
})();
