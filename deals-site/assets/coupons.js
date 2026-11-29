/* Coupon pages: copy / reveal / search + GA4 events (consent-gated gtag; no personal data).
   Events: coupon_view (sent to GA4 as view_deal; once per card per page view), coupon_copy, coupon_reveal, coupon_get_deal, coupon_expired_report.
   Pure helpers are exported for the Node unit tests (tests/js/coupons.test.mjs). */
(function (root) {
  "use strict";
  var GSC = {
    // one event per coupon per type per page view
    makeDeduper: function () {
      var seen = {};
      return function (type, id) {
        var k = type + "|" + id;
        if (seen[k]) return false;
        seen[k] = true;
        return true;
      };
    },
    norm: function (s) {
      return String(s || "").toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/[^a-z0-9 ]+/g, " ").trim();
    },
    // every search word must appear in brand + title + category
    matches: function (text, query) {
      var words = GSC.norm(query).split(/\s+/).filter(Boolean);
      var hay = GSC.norm(text);
      return words.every(function (w) { return hay.indexOf(w) !== -1; });
    },
    utm: function (search) {
      var out = {};
      String(search || "").replace(/^\?/, "").split("&").forEach(function (kv) {
        var p = kv.split("=");
        if (/^utm_(source|medium|campaign)$/.test(p[0]) && p[1]) out[p[0]] = decodeURIComponent(p[1]).slice(0, 80);
      });
      return out;
    }
  };
  if (typeof module !== "undefined" && module.exports) module.exports = GSC;
  if (typeof document === "undefined") return;  // Node unit tests stop here

  var once = GSC.makeDeduper();
  var utm = GSC.utm(location.search);
  function send(type, card, extra) {
    var id = card.getAttribute("data-cpn");
    // views/reveals/get-deal/reports: once per page view; copies: every real copy (the button locks for 800 ms)
    if (type !== "coupon_copy" && !once(type, id)) return;
    var p = { coupon_id: id, brand: card.getAttribute("data-brand"), network: card.getAttribute("data-network") || undefined,
              campaign_id: card.getAttribute("data-campaign") || undefined, page_location: location.pathname };
    for (var k in utm) p[k] = utm[k];
    for (var x in extra || {}) p[x] = extra[x];
    // GA4 recommended-style name for a deal impression; the other coupon events keep their names
    var gname = type === "coupon_view" ? "view_deal" : type;
    if (window.gtag) { try { gtag("event", gname, p); } catch (e) {} }
  }
  function msg(card, text) {
    var m = card.querySelector(".cpn__msg");
    if (m) { m.textContent = text; setTimeout(function () { if (m.textContent === text) m.textContent = ""; }, 4000); }
  }
  function copy(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
    return new Promise(function (resolve, reject) {
      var ta = document.createElement("textarea");
      ta.value = text; ta.setAttribute("readonly", ""); ta.style.position = "fixed"; ta.style.opacity = "0";
      document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy") ? resolve() : reject(); } catch (e) { reject(e); }
      document.body.removeChild(ta);
    });
  }
  var cards = Array.prototype.slice.call(document.querySelectorAll(".cpn"));
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { send("coupon_view", en.target); io.unobserve(en.target); } });
    }, { threshold: 0.5 });
    cards.forEach(function (c) { io.observe(c); });
  }
  document.addEventListener("click", function (ev) {
    var card = ev.target.closest && ev.target.closest(".cpn");
    if (!card) return;
    var codeEl = card.querySelector("code[data-code]");
    if (ev.target.closest("[data-reveal]")) {
      codeEl.textContent = codeEl.getAttribute("data-code");
      codeEl.removeAttribute("data-masked");
      ev.target.closest("[data-reveal]").hidden = true;
      var cb = card.querySelector("[data-copy]"); if (cb) cb.hidden = false;
      send("coupon_reveal", card);
    } else if (ev.target.closest("[data-copy]")) {
      var btn = ev.target.closest("[data-copy]");
      if (btn.disabled) return;
      btn.disabled = true;  // no double submissions
      copy(codeEl.getAttribute("data-code")).then(function () {
        msg(card, "Code copied. Paste it at checkout on the brand's site.");
        send("coupon_copy", card);
      }, function () {
        var r = document.createRange(); r.selectNodeContents(codeEl);
        var s = window.getSelection(); s.removeAllRanges(); s.addRange(r);
        msg(card, "Couldn't copy automatically: the code is selected, press and hold (or Ctrl/Cmd+C) to copy.");
      }).then(function () { setTimeout(function () { btn.disabled = false; }, 800); });
    } else if (ev.target.closest("[data-go]")) {
      send("coupon_get_deal", card, { link_url: ev.target.closest("[data-go]").href });
    } else if (ev.target.closest("[data-report]")) {
      send("coupon_expired_report", card);
      ev.target.closest("[data-report]").disabled = true;
      msg(card, "Thanks, we'll re-check this offer.");
    }
  });
  var box = document.querySelector("[data-cpn-search]");
  if (box) {
    box.addEventListener("input", function () {
      var shown = 0;
      cards.forEach(function (c) {
        var ok = GSC.matches(c.getAttribute("data-brand") + " " + c.textContent + " " + c.getAttribute("data-cat"), box.value);
        c.hidden = !ok; if (ok) shown++;
      });
      var none = document.querySelector("[data-cpn-none]"); if (none) none.hidden = shown !== 0;
    });
  }
})(this);
