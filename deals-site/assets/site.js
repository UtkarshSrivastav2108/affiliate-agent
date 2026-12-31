/* Going Social Deals site script (no framework, no dependencies).
 * Pure logic lives in GS (exported for node tests): search scoring + highlighting, filter/sort/URL state,
 * facet counts, saved/recent list helpers, theme choice. The DOM part wires: theme toggle, header menus,
 * search suggestions (combobox), listing filters/sort/load-more, wishlist + recently viewed (localStorage,
 * with clear controls), share/copy link, back-to-top and analytics events (window.gsTrack, no personal data).
 */
var GS = (function () {
  "use strict";
  function norm(s) {
    return String(s == null ? "" : s).toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "")
      .replace(/&/g, " and ").replace(/[^a-z0-9]+/g, " ").trim();
  }
  function tokens(q) { var n = norm(q); return n ? n.split(" ") : []; }
  var FIELDS = [["title", 10], ["brand", 9], ["type", 7], ["category", 6], ["blurb", 2]];

  /* Every token must match some field (AND). Word-start matches score the field weight, substring
     matches (3+ chars, also across joined words, e.g. "powerbank") half of it. */
  function scoreItem(item, toks) {
    if (!toks.length) return 0;
    var total = 0, i, j;
    var cache = item.__n || (item.__n = FIELDS.map(function (f) {
      var n = norm(item[f[0]]); return { words: n ? n.split(" ") : [], joined: n.replace(/ /g, ""), w: f[1] };
    }));
    for (i = 0; i < toks.length; i++) {
      var t = toks[i], best = 0;
      if (item.key && t === String(item.key).toLowerCase()) { best = 20; }
      for (j = 0; j < cache.length; j++) {
        var f = cache[j], s = 0;
        for (var k = 0; k < f.words.length; k++) { if (f.words[k].indexOf(t) === 0) { s = f.w; break; } }
        if (!s && t.length >= 3 && f.joined.indexOf(t) !== -1) s = f.w / 2;
        if (s > best) best = s;
      }
      if (!best) return 0;
      total += best;
    }
    var title = norm(item.title);
    if (toks.length > 1 && title.indexOf(toks.join(" ")) !== -1) total += 5;
    return total;
  }
  function search(items, q, limit) {
    var toks = tokens(q);
    if (!toks.length) return [];
    var out = [];
    items.forEach(function (it) { var s = scoreItem(it, toks); if (s > 0) out.push({ item: it, score: s }); });
    out.sort(function (a, b) { return b.score - a.score || (a.item.rank || 0) - (b.item.rank || 0); });
    return (limit ? out.slice(0, limit) : out).map(function (r) { return r.item; });
  }
  function esc(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function highlight(text, q) {
    var out = esc(text), toks = tokens(q).filter(function (t) { return t.length > 0; });
    if (!toks.length) return out;
    toks.sort(function (a, b) { return b.length - a.length; });
    var re = new RegExp("(?<![A-Za-z0-9&#])(" + toks.map(function (t) { return t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }).join("|") + ")", "gi");
    return out.replace(re, "<mark>$1</mark>");
  }

  var GROUPS = ["category", "brand", "type", "store"];
  function parseState(qs) {
    var p = new URLSearchParams(qs || "");
    var st = { q: p.get("q") || "", sort: p.get("sort") || "rec", f: {}, min: num(p.get("min")), max: num(p.get("max")) };
    GROUPS.forEach(function (g) { var v = p.get(g); st.f[g] = v ? v.split(",").filter(Boolean) : []; });
    return st;
  }
  function num(v) { var n = v === null || v === "" || v === undefined ? NaN : Number(v); return isFinite(n) ? n : null; }
  function toQuery(st) {
    var p = new URLSearchParams();
    if (st.q) p.set("q", st.q);
    GROUPS.forEach(function (g) { if (st.f[g] && st.f[g].length) p.set(g, st.f[g].join(",")); });
    if (st.min != null) p.set("min", st.min);
    if (st.max != null) p.set("max", st.max);
    if (st.sort && st.sort !== "rec") p.set("sort", st.sort);
    var s = p.toString();
    return s ? "?" + s : "";
  }
  function matches(item, st, skip) {
    for (var i = 0; i < GROUPS.length; i++) {
      var g = GROUPS[i], sel = st.f[g];
      if (g === skip || !sel || !sel.length) continue;
      if (sel.indexOf(item[g] || "") === -1) return false;      // OR within a group, AND across groups
    }
    if (st.min != null && !(item.price != null && item.price >= st.min)) return false;
    if (st.max != null && !(item.price != null && item.price <= st.max)) return false;
    if (st.q && !scoreItem(item, tokens(st.q))) return false;
    return true;
  }
  function filterItems(items, st) { return items.filter(function (it) { return matches(it, st); }); }
  function sortItems(items, sort, q) {
    var a = items.slice(), toks = tokens(q);
    var cmpRank = function (x, y) { return (x.rank || 0) - (y.rank || 0); };
    if (sort === "name") a.sort(function (x, y) { return String(x.title).localeCompare(String(y.title)); });
    else if (sort === "new") a.sort(function (x, y) { return String(y.added || "").localeCompare(String(x.added || "")) || cmpRank(x, y); });
    else if (sort === "price-asc" || sort === "price-desc") {
      var dir = sort === "price-asc" ? 1 : -1;
      a.sort(function (x, y) {
        if (x.price == null && y.price == null) return cmpRank(x, y);
        if (x.price == null) return 1; if (y.price == null) return -1;
        return dir * (x.price - y.price) || cmpRank(x, y);
      });
    } else if (toks.length) a.sort(function (x, y) { return scoreItem(y, toks) - scoreItem(x, toks) || cmpRank(x, y); });
    else a.sort(cmpRank);
    return a;
  }
  function facetCounts(items, st, group) {
    var c = {};
    items.forEach(function (it) { if (matches(it, st, group)) { var v = it[group] || ""; c[v] = (c[v] || 0) + 1; } });
    return c;
  }
  function listAdd(list, key, max) {
    var out = [key].concat((list || []).filter(function (k) { return k !== key; }));
    return out.slice(0, max || 12);
  }
  function listToggle(list, key) {
    list = list || [];
    return list.indexOf(key) === -1 ? [listAdd(list, key, 200), true] : [list.filter(function (k) { return k !== key; }), false];
  }
  function nextTheme(current, systemDark) {
    var eff = current === "light" || current === "dark" ? current : (systemDark ? "dark" : "light");
    return eff === "dark" ? "light" : "dark";
  }
  return { norm: norm, tokens: tokens, scoreItem: scoreItem, search: search, esc: esc, highlight: highlight,
    parseState: parseState, toQuery: toQuery, filterItems: filterItems, sortItems: sortItems, facetCounts: facetCounts,
    listAdd: listAdd, listToggle: listToggle, nextTheme: nextTheme, GROUPS: GROUPS };
})();
if (typeof module !== "undefined" && module.exports) module.exports = GS;

if (typeof document !== "undefined") (function () {
  "use strict";
  var d = document, de = d.documentElement;
  var reduce = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  var IC = {
    x: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>',
    clock: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>',
    heart: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 20.5s-7.5-4.6-9.3-9.2C1.4 8 3.4 4.5 7 4.5c2 0 3.5 1.1 5 3 1.5-1.9 3-3 5-3 3.6 0 5.6 3.5 4.3 6.8-1.8 4.6-9.3 9.2-9.3 9.2z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    up: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>'
  };
  function get(k, def) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : def; } catch (e) { return def; } }
  function set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function del(k) { try { localStorage.removeItem(k); } catch (e) {} }
  // site.js can run before /track.js (both deferred): queue early events; track.js sends them once loaded
  function track(name, data) { try { if (window.gsTrack) window.gsTrack(name, data || {}); else (window.gsQ = window.gsQ || []).push([name, data || {}]); } catch (e) {} }
  function $(s, r) { return (r || d).querySelector(s); }
  function $$(s, r) { return Array.prototype.slice.call((r || d).querySelectorAll(s)); }
  var toastTimer;
  function toast(msg) {
    var t = $(".gs-toast") || d.body.appendChild(Object.assign(d.createElement("div"), { className: "gs-toast" }));
    t.setAttribute("role", "status"); t.textContent = msg; t.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(function () { t.hidden = true; }, 2200);
  }

  /* ---------------------------------------------------------------- theme */
  var sysDark = window.matchMedia ? matchMedia("(prefers-color-scheme: dark)") : { matches: false };
  function themeSync() {
    var dark = de.dataset.theme ? de.dataset.theme === "dark" : sysDark.matches;
    $$("[data-theme-toggle]").forEach(function (b) {
      b.setAttribute("aria-pressed", dark ? "true" : "false");
      b.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
      b.title = dark ? "Light mode" : "Dark mode";
    });
  }
  d.addEventListener("click", function (e) {
    var b = e.target.closest("[data-theme-toggle]");
    if (b) {
      var t = GS.nextTheme(de.dataset.theme, sysDark.matches);
      de.dataset.theme = t; try { localStorage.setItem("gs-theme", t); } catch (er) {}
      themeSync(); track("theme_toggle", { theme: t });
    }
    if (e.target.closest("[data-theme-reset]")) {
      delete de.dataset.theme; try { localStorage.removeItem("gs-theme"); } catch (er) {}
      themeSync(); toast("Theme follows your device again");
    }
  });
  if (sysDark.addEventListener) sysDark.addEventListener("change", themeSync);
  themeSync();

  /* ---------------------------------------------------------------- panels (dialogs) */
  var openPanel = null;
  function focusables(el) {
    return $$('a[href],button:not([disabled]),input:not([disabled]),select,textarea,[tabindex]:not([tabindex="-1"])', el)
      .filter(function (x) { return x.offsetParent !== null || x === d.activeElement; });
  }
  function open(panel, opener, cls) {
    if (openPanel) close();
    var scrim = d.createElement("div"); scrim.className = "gs-scrim"; scrim.addEventListener("click", close);
    d.body.appendChild(scrim);
    if (cls) panel.classList.add(cls); else panel.hidden = false;
    panel.setAttribute("role", "dialog"); panel.setAttribute("aria-modal", "true");
    d.body.style.overflow = "hidden";
    openPanel = { panel: panel, opener: opener, scrim: scrim, cls: cls };
    if (opener) opener.setAttribute("aria-expanded", "true");
    var f = focusables(panel); (f[0] || panel).focus();
  }
  function close() {
    if (!openPanel) return;
    var o = openPanel; openPanel = null;
    if (o.cls) o.panel.classList.remove(o.cls); else o.panel.hidden = true;
    o.panel.removeAttribute("role"); o.panel.removeAttribute("aria-modal");
    o.scrim.remove(); d.body.style.overflow = "";
    if (o.opener) { o.opener.setAttribute("aria-expanded", "false"); o.opener.focus(); }
  }
  d.addEventListener("keydown", function (e) {
    if (!openPanel) return;
    if (e.key === "Escape") { e.preventDefault(); close(); return; }
    if (e.key === "Tab") {
      var f = focusables(openPanel.panel); if (!f.length) return;
      var first = f[0], last = f[f.length - 1];
      if (e.shiftKey && d.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && d.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  });
  d.addEventListener("click", function (e) {
    var m = e.target.closest("[data-menu-open]");
    if (m) { var p = d.getElementById("gs-menu"); if (p) open(p, m); }
    if (e.target.closest("[data-menu-close]")) close();
  });

  /* ---------------------------------------------------------------- dropdowns */
  function closeDD(except) {
    $$("[data-dd-btn][aria-expanded='true']").forEach(function (b) {
      if (b === except) return; b.setAttribute("aria-expanded", "false");
      var m = d.getElementById(b.getAttribute("aria-controls")); if (m) m.hidden = true;
    });
  }
  d.addEventListener("click", function (e) {
    var b = e.target.closest("[data-dd-btn]");
    if (b) {
      var m = d.getElementById(b.getAttribute("aria-controls")), opening = b.getAttribute("aria-expanded") !== "true";
      closeDD(b); b.setAttribute("aria-expanded", opening ? "true" : "false"); if (m) m.hidden = !opening;
      if (opening && m) { var a = $("a", m); if (a && e.detail === 0) a.focus(); }
      return;
    }
    if (!e.target.closest(".gs-dd__menu")) closeDD();
  });
  d.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { var b = $("[data-dd-btn][aria-expanded='true']"); if (b) { closeDD(); b.focus(); } }
    var menu = e.target.closest && e.target.closest(".gs-dd__menu");
    if (menu && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault(); var links = $$("a", menu), i = links.indexOf(d.activeElement);
      links[(i + (e.key === "ArrowDown" ? 1 : -1) + links.length) % links.length].focus();
    }
  });

  /* ---------------------------------------------------------------- index */
  var indexP = null;
  function loadIndex() {
    if (!indexP) indexP = fetch("/search-index.json").then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (j) { return j.items || []; }).catch(function () { indexP = null; return []; });
    return indexP;
  }
  function imgTag(it, cls) {
    // no photo: the compact theme-aware panel (same box size); representative photos keep their "Similar item" tag
    if (!it.img) return '';
    return '<img class="' + (cls || "") + '" src="' + GS.esc(it.img) + '" alt="" width="800" height="500" loading="lazy" decoding="async" data-fb="'
      + GS.esc((it.fb || []).join("|")) + '" onerror="var f=(this.dataset.fb||\'\').split(\'|\').filter(Boolean);if(f.length){this.dataset.fb=f.slice(1).join(\'|\');this.src=f[0];}else{this.onerror=null;var m=this.parentNode;m.classList.add(\'noimg\');m.setAttribute(\'data-note\',\'Product photos on the store page\');this.remove();}">';
  }
  function cardHTML(it, placement) {
    var saved = (get("gs-saved", []) || []).indexOf(it.key) !== -1;
    var meta = [it.brand ? "<b>" + GS.esc(it.brand) + "</b>" : "", GS.esc(it.type || it.category)].filter(Boolean).join("<span aria-hidden='true'>·</span>");
    return '<article class="pcard" data-key="' + GS.esc(it.key) + '" data-placement="' + GS.esc(placement || "") + '">'
      + '<div class="pcard__media"><div class="media' + (it.photo ? " photo" : "") + (it.rep ? " rep" : "") + (it.img ? "" : " noimg")
      + '"' + (it.img ? "" : ' data-note="Photo on ' + GS.esc(it.store || "the store") + '"') + '>' + imgTag(it)
      + (it.rep ? '<span class="media__tag">Similar item</span>' : '') + '</div></div>'
      + '<button class="pcard__save" type="button" data-save="' + GS.esc(it.key) + '" aria-pressed="' + saved + '" aria-label="Save ' + GS.esc(it.title) + '">' + IC.heart + '</button>'
      + '<div class="pcard__body"><div class="pcard__meta">' + meta + '</div>'
      + '<h3 class="pcard__title"><a href="' + GS.esc(it.url) + '">' + GS.esc(it.title) + '</a></h3>'
      + '<p class="pcard__blurb">' + GS.esc(it.blurb || "") + '</p>'
      + '<div class="pcard__foot"><a class="gs-btn gs-btn--primary pcard__buy" href="' + GS.esc(it.buy) + '" target="_blank" rel="sponsored nofollow noopener"><span lang="hi">' + GS.esc(/^https:\/\/(www\.)?wishlink\.com\//.test(it.buy) ? 'Wishlink पर देखें' : it.store === 'Amazon' ? 'Amazon पर देखें' : 'उत्पाद देखें') + '</span></a>'
      + '<p class="pcard__fine">Sold by the store · affiliate link</p></div></div></article>';
  }

  /* ---------------------------------------------------------------- search suggestions */
  function addHistory(q) { q = String(q || "").trim(); if (q.length < 2) return; set("gs-search-history", GS.listAdd(get("gs-search-history", []), q, 8)); }
  $$("form[data-suggest]").forEach(function (form, n) {
    var input = $("input[type=search]", form), clear = $(".gs-search__clear", form), box = $(".gs-suggest", form);
    if (!input || !box) return;
    var active = -1, opts = [], timer;
    var lid = "gs-sugg-" + n;
    box.id = lid; input.setAttribute("role", "combobox"); input.setAttribute("aria-controls", lid);
    input.setAttribute("aria-expanded", "false"); input.setAttribute("aria-autocomplete", "list");
    function syncClear() { if (clear) clear.hidden = !input.value; }
    function show(on) { box.hidden = !on; input.setAttribute("aria-expanded", on ? "true" : "false"); if (!on) { active = -1; input.removeAttribute("aria-activedescendant"); } }
    function setActive(i) {
      opts.forEach(function (o, j) { o.setAttribute("aria-selected", j === i ? "true" : "false"); });
      active = i;
      if (i >= 0 && opts[i]) { input.setAttribute("aria-activedescendant", opts[i].id); opts[i].scrollIntoView({ block: "nearest" }); }
      else input.removeAttribute("aria-activedescendant");
    }
    function render() {
      var q = input.value.trim();
      if (!q) {
        var hist = get("gs-search-history", []);
        if (!hist.length) { show(false); return; }
        box.innerHTML = '<div class="gs-suggest__head"><span>Recent searches</span><button type="button" data-hist-clear>Clear</button></div><ul role="listbox" aria-label="Recent searches">'
          + hist.map(function (h, i) { return '<li><a class="gs-opt gs-opt--hist" role="option" id="' + lid + '-o' + i + '" href="/search.html?q=' + encodeURIComponent(h) + '" data-q="' + GS.esc(h) + '">' + IC.clock + '<span class="gs-opt__t">' + GS.esc(h) + '</span></a></li>'; }).join("") + "</ul>";
        opts = $$("[role=option]", box); setActive(-1); show(true); return;
      }
      loadIndex().then(function (items) {
        if (input.value.trim() !== q) return;
        var all = GS.search(items, q), top = all.slice(0, 6);
        if (!top.length) {
          box.innerHTML = '<div class="gs-suggest__empty" role="status">No products match “' + GS.esc(q) + '”. Try a shorter word, a brand, or browse <a href="/picks.html">all picks</a>.</div>';
          opts = []; show(true); return;
        }
        box.innerHTML = '<div class="gs-suggest__head"><span>' + all.length + (all.length === 1 ? " product" : " products") + '</span></div><ul role="listbox" aria-label="Product suggestions">'
          + top.map(function (it, i) {
            return '<li><a class="gs-opt" role="option" id="' + lid + '-o' + i + '" href="' + GS.esc(it.url) + '" data-key="' + GS.esc(it.key) + '">' + imgTag(it)
              + '<span><span class="gs-opt__t">' + GS.highlight(it.title, q) + '</span><span class="gs-opt__m">' + GS.esc([it.brand, it.type || it.category].filter(Boolean).join(" · ")) + '</span></span></a></li>';
          }).join("") + '</ul><a class="gs-suggest__all" role="option" id="' + lid + '-all" href="/search.html?q=' + encodeURIComponent(q) + '">See all ' + all.length + ' results</a>';
        opts = $$("[role=option]", box); setActive(-1); show(true);
      });
    }
    input.addEventListener("focus", function () { loadIndex(); render(); });
    input.addEventListener("input", function () { syncClear(); clearTimeout(timer); timer = setTimeout(render, 60); });
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (box.hidden) { render(); return; }
        e.preventDefault(); if (!opts.length) return;
        var i = active + (e.key === "ArrowDown" ? 1 : -1);
        setActive(i < -1 ? opts.length - 1 : i >= opts.length ? -1 : i);
      } else if (e.key === "Enter" && active >= 0 && opts[active]) {
        e.preventDefault(); addHistory(opts[active].dataset.q || input.value);
        track("search_result_clicked", { product: opts[active].dataset.key || "", position: active + 1 });
        location.href = opts[active].href;
      } else if (e.key === "Escape") {
        if (!box.hidden) { e.preventDefault(); show(false); }
      }
    });
    box.addEventListener("mousedown", function (e) { if (e.target.closest("button")) e.preventDefault(); });
    box.addEventListener("click", function (e) {
      if (e.target.closest("[data-hist-clear]")) { del("gs-search-history"); show(false); input.focus(); return; }
      var a = e.target.closest("a.gs-opt");
      if (a) { addHistory(a.dataset.q || input.value); if (a.dataset.key) track("search_result_clicked", { product: a.dataset.key, position: opts.indexOf(a) + 1 }); }
    });
    if (clear) clear.addEventListener("click", function () { input.value = ""; syncClear(); input.focus(); render(); input.dispatchEvent(new Event("gs-clear")); });
    form.addEventListener("submit", function (e) {
      var q = input.value.trim();
      if (!q) { e.preventDefault(); input.focus(); return; }
      addHistory(q);
      loadIndex().then(function (items) { track("search_used", { length: q.length, results: GS.search(items, q).length, where: form.dataset.suggest }); });
    });
    d.addEventListener("click", function (e) { if (!form.contains(e.target)) show(false); });
    var pq = GS.parseState(location.search).q;
    if (pq && form.hasAttribute("data-prefill")) input.value = pq;
    syncClear();
  });
  d.addEventListener("click", function (e) {
    var t = e.target.closest("[data-search-toggle]");
    if (!t) return;
    var s = $(".gs-header__search"); if (!s) return;
    var on = !s.classList.contains("is-open"); s.classList.toggle("is-open", on); t.setAttribute("aria-expanded", on ? "true" : "false");
    if (on) { var i = $("input", s); if (i) i.focus(); }
  });

  /* ---------------------------------------------------------------- listing: filters, sort, URL */
  var L = $("[data-listing]");
  if (L) (function () {
    var grid = $(".pgrid", L), cards = $$(".pcard", grid), PAGE = 24, shown = PAGE;
    var items = cards.map(function (c) {
      var ds = c.dataset;
      return { el: c, key: ds.key, title: ds.title, brand: ds.brand || "", category: ds.category || "", type: ds.type || "", store: ds.store || "",
        rank: +ds.rank || 0, added: ds.added || "", price: ds.price ? +ds.price : null, blurb: ((c.querySelector(".pcard__blurb") || {}).textContent || "") };
    });
    var st = GS.parseState(location.search);
    var countEl = $("[data-count]", L), chips = $("[data-chips]", L), empty = $("[data-empty]", L), more = $("[data-more]", L);
    var qIn = $("[data-q]", L), sortSel = $("[data-sort]", L), minIn = $("[data-min]", L), maxIn = $("[data-max]", L);
    var panel = $(".filters", L), applyBtn = $("[data-filters-apply]", L);
    function syncControls() {
      $$("input[data-f]", L).forEach(function (i) {
        i.checked = (st.f[i.dataset.f] || []).indexOf(i.value) !== -1;
        var more = i.closest(".fmore"); if (i.checked && more && more.hidden) { more.hidden = false; var b = more.nextElementSibling; if (b) b.hidden = true; }
      });
      if (qIn) { qIn.value = st.q; var c = qIn.closest("form") && $(".gs-search__clear", qIn.closest("form")); if (c) c.hidden = !st.q; }
      if (sortSel) { if (!$('option[value="' + st.sort + '"]', sortSel)) st.sort = "rec"; sortSel.value = st.sort; }
      if (minIn) minIn.value = st.min == null ? "" : st.min;
      if (maxIn) maxIn.value = st.max == null ? "" : st.max;
    }
    function labelOf(g, v) { var i = $('input[data-f="' + g + '"][value="' + CSS.escape(v) + '"]', L); return i ? i.dataset.label || v : v; }
    function render(push) {
      var res = GS.sortItems(GS.filterItems(items, st), st.sort, st.q);
      var keep = {}; res.forEach(function (r) { keep[r.key] = 1; });
      res.forEach(function (r, i) { grid.appendChild(r.el); r.el.hidden = i >= shown; });
      items.forEach(function (it) { if (!keep[it.key]) it.el.hidden = true; });
      var n = res.length, total = items.length;
      if (countEl) countEl.innerHTML = n === total ? "<b>" + total + "</b> " + (total === 1 ? "product" : "products") : "<b>" + n + "</b> of " + total + " products";
      if (applyBtn) applyBtn.textContent = "Show " + n + (n === 1 ? " result" : " results");
      if (empty) empty.hidden = n > 0;
      grid.hidden = n === 0;
      if (more) { more.hidden = n <= shown; var b = $("button", more); if (b) b.textContent = "Show more (" + (n - Math.min(n, shown)) + ")"; }
      GS.GROUPS.forEach(function (g) {
        var counts = GS.facetCounts(items, st, g);
        $$('input[data-f="' + g + '"]', L).forEach(function (i) {
          var c = counts[i.value] || 0, em = i.parentNode.querySelector("em"); if (em) em.textContent = c;
          i.parentNode.classList.toggle("is-zero", !c && !i.checked);
        });
      });
      if (chips) {
        var html = [];
        GS.GROUPS.forEach(function (g) { (st.f[g] || []).forEach(function (v) { html.push('<button type="button" class="chip-x" data-chip="' + g + '" data-v="' + GS.esc(v) + '" aria-label="Remove filter ' + GS.esc(labelOf(g, v)) + '">' + GS.esc(labelOf(g, v)) + IC.x + '</button>'); }); });
        if (st.q) html.unshift('<button type="button" class="chip-x" data-chip="q" aria-label="Remove search ' + GS.esc(st.q) + '">“' + GS.esc(st.q) + '”' + IC.x + '</button>');
        if (st.min != null || st.max != null) html.push('<button type="button" class="chip-x" data-chip="price" aria-label="Remove price filter">₹' + (st.min || 0) + "–" + (st.max == null ? "any" : st.max) + IC.x + '</button>');
        if (html.length) html.push('<button type="button" class="chip-clear" data-clear-all>Clear all</button>');
        chips.innerHTML = html.join(""); chips.hidden = !html.length;
      }
      var url = location.pathname + GS.toQuery(st) + location.hash;
      if (url !== location.pathname + location.search + location.hash) history[push ? "pushState" : "replaceState"]({ gs: 1 }, "", url);
    }
    function change(push) { shown = PAGE; render(push); }
    L.addEventListener("change", function (e) {
      var i = e.target;
      if (i.matches("input[data-f]")) {
        var g = i.dataset.f, arr = st.f[g] || [];
        st.f[g] = i.checked ? arr.concat([i.value]) : arr.filter(function (v) { return v !== i.value; });
        if (i.checked) track("filter_applied", { group: g, value: i.value });
        change(true);
      } else if (i.matches("[data-sort]")) { st.sort = i.value; track("sort_changed", { sort: i.value }); change(true); }
      else if (i.matches("[data-min],[data-max]")) {
        st.min = minIn && minIn.value !== "" ? +minIn.value : null; st.max = maxIn && maxIn.value !== "" ? +maxIn.value : null;
        track("filter_applied", { group: "price", value: (st.min || 0) + "-" + (st.max || "") }); change(true);
      }
    });
    var qt;
    if (qIn) {
      var qForm = qIn.closest("form");
      qIn.addEventListener("input", function () {
        clearTimeout(qt); var c = qForm && $(".gs-search__clear", qForm); if (c) c.hidden = !qIn.value;
        qt = setTimeout(function () { st.q = qIn.value.trim(); change(false); if (st.q) track("search_used", { length: st.q.length, where: "listing" }); }, 120);
      });
      qIn.addEventListener("gs-clear", function () { st.q = ""; change(true); });
      if (qForm) qForm.addEventListener("submit", function (e) { e.preventDefault(); st.q = qIn.value.trim(); addHistory(st.q); change(true); });
    }
    L.addEventListener("click", function (e) {
      var c = e.target.closest("[data-chip]");
      if (c) {
        var g = c.dataset.chip;
        if (g === "q") st.q = ""; else if (g === "price") { st.min = st.max = null; } else st.f[g] = (st.f[g] || []).filter(function (v) { return v !== c.dataset.v; });
        syncControls(); change(true); return;
      }
      if (e.target.closest("[data-clear-all]") || e.target.closest("[data-filters-reset]")) {
        st = { q: "", sort: st.sort, f: {}, min: null, max: null }; GS.GROUPS.forEach(function (g) { st.f[g] = []; });
        syncControls(); change(true); return;
      }
      if (e.target.closest("[data-more] button")) { shown += PAGE; render(false); return; }
      var fm = e.target.closest("[data-fmore]");
      if (fm) { var box = d.getElementById(fm.getAttribute("aria-controls")); if (box) { box.hidden = false; fm.hidden = true; var first = $("input", box); if (first) first.focus(); } return; }
      var fo = e.target.closest("[data-filters-open]");
      if (fo && panel) { open(panel, fo, "is-open"); return; }
      if (e.target.closest("[data-filters-close]") || e.target.closest("[data-filters-apply]")) close();
    });
    window.addEventListener("popstate", function () { st = GS.parseState(location.search); syncControls(); shown = PAGE; render(false); });
    window.addEventListener("resize", function () { if (openPanel && openPanel.panel === panel && innerWidth >= 1024) close(); });
    syncControls(); render(false);
    if (location.hash) { var t = d.getElementById(location.hash.slice(1)); if (t) { t.hidden = false; setTimeout(function () { t.scrollIntoView(); }, 0); } }
  })();

  /* ---------------------------------------------------------------- saved (wishlist) */
  function savedSync() {
    var s = get("gs-saved", []);
    $$("[data-save]").forEach(function (b) { b.setAttribute("aria-pressed", s.indexOf(b.dataset.save) !== -1 ? "true" : "false"); });
    $$("[data-saved-count]").forEach(function (c) { c.textContent = s.length; c.hidden = !s.length; });
  }
  d.addEventListener("click", function (e) {
    var b = e.target.closest("[data-save]");
    if (b) {
      e.preventDefault();
      var r = GS.listToggle(get("gs-saved", []), b.dataset.save); set("gs-saved", r[0]); savedSync();
      toast(r[1] ? "Saved. Find it under Saved ♡" : "Removed from saved");
      if (r[1]) track("wishlist_added", { product: b.dataset.save });
      var page = $("[data-saved-page]"); if (page && !r[1]) renderSaved(page);
    }
    if (e.target.closest("[data-saved-clear]")) { del("gs-saved"); savedSync(); var p = $("[data-saved-page]"); if (p) renderSaved(p); toast("Saved list cleared"); }
  });
  function renderSaved(page) {
    var keys = get("gs-saved", []), grid = $(".pgrid", page), empty = $("[data-empty]", page), clr = $("[data-saved-clear]");
    loadIndex().then(function (items) {
      var by = {}; items.forEach(function (i) { by[i.key] = i; });
      var list = keys.map(function (k) { return by[k]; }).filter(Boolean);
      grid.innerHTML = list.map(function (i) { return cardHTML(i, "saved"); }).join("");
      grid.hidden = !list.length; empty.hidden = !!list.length; if (clr) clr.hidden = !list.length;
    });
  }
  var sp = $("[data-saved-page]"); if (sp) renderSaved(sp);
  savedSync();

  /* ---------------------------------------------------------------- recently viewed */
  var cur = d.body.dataset.product;
  if (cur) { set("gs-recent", GS.listAdd(get("gs-recent", []), cur, 12)); track("product_detail_viewed", { product: cur, category: d.body.dataset.category || "" }); }
  $$("[data-recent]").forEach(function (sec) {
    var keys = get("gs-recent", []).filter(function (k) { return k !== cur; });
    if (!keys.length) return;
    loadIndex().then(function (items) {
      var by = {}; items.forEach(function (i) { by[i.key] = i; });
      var list = keys.map(function (k) { return by[k]; }).filter(Boolean).slice(0, 8);
      if (!list.length) return;
      $(".rail__track, .pgrid", sec).innerHTML = list.map(function (i) { return cardHTML(i, "recent"); }).join("");
      sec.hidden = false;
    });
  });
  d.addEventListener("click", function (e) {
    if (e.target.closest("[data-recent-clear]")) { del("gs-recent"); $$("[data-recent]").forEach(function (s) { s.hidden = true; }); toast("Recently viewed cleared"); }
  });

  d.addEventListener("submit", function (e) { if (e.target.matches && e.target.matches("[data-newsletter]")) track("newsletter_signup_submit", { page: location.pathname }); });

  /* ---------------------------------------------------------------- share, rails, back to top */
  d.addEventListener("click", function (e) {
    var s = e.target.closest("[data-share]");
    if (s) {
      var url = s.dataset.share || location.href, title = s.dataset.title || d.title;
      if (navigator.share) { navigator.share({ title: title, url: url }).catch(function () {}); return; }
      if (navigator.clipboard) navigator.clipboard.writeText(url).then(function () { toast("Link copied"); }, function () { toast(url); });
      else toast(url);
    }
    var rb = e.target.closest("[data-rail-dir]");
    if (rb) { var tr = $(".rail__track", rb.closest(".rail-wrap")); if (tr) tr.scrollBy({ left: (+rb.dataset.railDir) * tr.clientWidth * .9, behavior: reduce ? "auto" : "smooth" }); }
  });
  var top = d.createElement("button");
  top.type = "button"; top.className = "gs-top"; top.hidden = true; top.setAttribute("aria-label", "Back to top"); top.innerHTML = IC.up;
  top.addEventListener("click", function () { window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" }); var m = d.getElementById("main"); if (m) m.focus({ preventScroll: true }); });
  d.body.appendChild(top);
  var ticking = false;
  window.addEventListener("scroll", function () {
    if (ticking) return; ticking = true;
    requestAnimationFrame(function () { top.hidden = window.scrollY < 900; ticking = false; });
  }, { passive: true });

  /* ---------------------------------------------------------------- analytics (no personal data)
     Store/affiliate clicks are tracked ONCE, by track.js ("affiliate_outbound_clicked"); here only on-site clicks. */
  d.addEventListener("click", function (e) {
    var a = e.target.closest("a[href]"); if (!a || /\bsponsored\b/.test(a.rel)) return;
    var card = a.closest(".pcard, .feature__lead"), key = card ? (card.dataset.key || "") : "";
    var place = (a.closest("[data-placement]") || {}).dataset; place = place ? place.placement : "";
    if (card && key) track("product_card_clicked", { product: key, placement: place });
    if (a.dataset.collection) track("collection_clicked", { collection: a.dataset.collection });
  }, true);
})();

/* Offer stripe: rotate one offer at a time every 6 s; pause on hover/focus; no rotation with reduced motion. */
(function () {
  if (typeof document === 'undefined') return;  // site.js is also loaded by the Node unit tests
  var bar = document.querySelector('.gs-offerbar');
  if (!bar) return;
  var items = bar.querySelectorAll('.gs-offer');
  bar.addEventListener('click', function (ev) {
    var a = ev.target.closest('.gs-offer');
    if (a && window.gtag) { try { gtag('event', 'offer_strip_click', { offer_text: a.textContent.trim().slice(0, 90), link_url: a.href }); } catch (e) {} }
  });
  if (items.length < 2 || (window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches)) return;
  var i = 0, paused = false;
  ['mouseenter', 'focusin'].forEach(function (t) { bar.addEventListener(t, function () { paused = true; }); });
  ['mouseleave', 'focusout'].forEach(function (t) { bar.addEventListener(t, function () { paused = false; }); });
  setInterval(function () {
    if (paused || document.hidden) return;
    var cur = items[i];
    cur.classList.add('is-fading');
    setTimeout(function () {
      cur.hidden = true; cur.classList.remove('is-fading', 'is-on');
      i = (i + 1) % items.length;
      var nx = items[i]; nx.classList.add('is-fading'); nx.hidden = false; nx.classList.add('is-on');
      requestAnimationFrame(function () { nx.classList.remove('is-fading'); });
    }, 400);
  }, 6000);
})();

/* Instagram landing page (/ig.html): one ig_landing_view per page view and ig_category_click on section chips.
   Sent through track.js (gsTrack: consent-gated, cleaned params incl. utm source). Outbound clicks stay
   affiliate_outbound_clicked (track.js) and card clicks product_card_clicked (above) — no duplicates. */
(function () {
  if (typeof document === 'undefined' || !document.body || document.body.getAttribute('data-ig-landing') !== '1') return;
  var sent = false;
  function view() { if (!sent && window.gsTrack) { sent = true; window.gsTrack('ig_landing_view', { placement: 'ig' }); } }
  if (document.readyState === 'complete') view(); else window.addEventListener('load', view);
  document.addEventListener('click', function (ev) {
    var a = ev.target.closest && ev.target.closest('[data-ig-cat]');
    if (a && window.gsTrack) window.gsTrack('ig_category_click', { category: a.getAttribute('data-ig-cat'), placement: 'ig' });
  });
})();
