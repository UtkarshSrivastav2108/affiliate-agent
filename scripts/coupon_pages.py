#!/usr/bin/env python3
"""Public coupon pages (called by build_site.py). Only LIVE coupons are shown (coupons_lib.is_live).

  /coupons.html                  always written; noindex + not in the sitemap while no coupon is live (honest empty state)
  /coupons/<category>.html       written when >=1 live coupon; indexable (sitemap) only with >=2 (never thin pages)
  /coupons/<brand-slug>.html     same thresholds
डील देखें (deal button) -> /go/<coupon-id> (302 rules from coupons_lib.redirect_rules; no user-supplied destinations).
Events (coupon_view/copy/reveal/get_deal/expired_report) are sent by /assets/coupons.js through the consent-gated gtag.
"""
import datetime as dt
import hashlib
import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import coupons_lib as cl  # noqa: E402
import site_layout as L  # noqa: E402

e = html.escape
MIN_INDEXABLE = 2
DISCLOSURE = ("Affiliate links: when you use a coupon or deal from this page we may earn a commission from the brand "
              "or network, at no extra cost to you. Codes are supplied by the brand or affiliate network; terms are set by the brand.")


def asset_v(site):
    f = Path(site) / "assets" / "coupons.js"
    return hashlib.md5(f.read_bytes()).hexdigest()[:10] if f.exists() else "0"


def discount_line(c):
    t, v = c.get("discount_type"), c.get("discount_value")
    if t == "percent" and v:
        return f"{v}% off"
    if t == "flat" and v:
        return f"{cl.fmt_inr(v)} off"
    return ""


def card(c, brand, today):
    is_code = c.get("type") in ("code", "tracking_code") and c.get("code")
    reveal = is_code and (c.get("exclusive") or c.get("type") == "tracking_code")
    chips = ['<span class="cpn__chip cpn__chip--aff">Affiliate</span>']
    chips.append(f'<span class="cpn__chip">{"Code" if is_code else "Deal"}</span>')
    if c.get("exclusive"):
        chips.append('<span class="cpn__chip cpn__chip--ex">Exclusive</span>')
    meta = []
    if c.get("min_order_paise"):
        meta.append(f"Min. order {cl.fmt_inr(c['min_order_paise'])}")
    if c.get("expiry_date"):
        meta.append(f"Valid till {dt.date.fromisoformat(c['expiry_date']):%d %b %Y}")
    if c.get("verified_at"):
        meta.append(f"Verified {c['verified_at'][:10]}")
    disc = discount_line(c)
    if is_code:
        code_html = (f'<div class="cpn__code"><code data-code="{e(c["code"])}"{" data-masked" if reveal else ""}>'
                     f'{"••••••" if reveal else e(c["code"])}</code>'
                     + (f'<button type="button" class="gs-btn gs-btn--ghost" data-reveal>Reveal code</button>' if reveal else "")
                     + f'<button type="button" class="gs-btn gs-btn--ghost" data-copy{" hidden" if reveal else ""}>Copy code</button></div>')
    else:
        code_html = '<p class="cpn__nocode">No code needed: the offer applies on the brand\'s site.</p>'
    terms = (f'<details class="cpn__terms"><summary>Terms</summary><p>{e(c["terms"])}</p></details>' if c.get("terms") else "")
    return f"""<article class="cpn" id="c-{e(c['id'])}" data-cpn="{e(c['id'])}" data-brand="{e(brand.get('name', ''))}"
  data-cat="{e(c.get('category', ''))}" data-network="{e(c.get('network') or '')}" data-campaign="{e(c.get('campaign') or '')}">
  <div class="cpn__top"><span class="cpn__brand">{e(brand.get('name', c.get('brand', '')))}</span>{''.join(chips)}</div>
  <h3 class="cpn__title">{e(c['title'])}</h3>
  {f'<p class="cpn__disc">{e(disc)}</p>' if disc else ''}
  {f'<p class="cpn__desc">{e(c["description"])}</p>' if c.get("description") else ''}
  {f'<ul class="cpn__meta">{"".join(f"<li>{e(m)}</li>" for m in meta)}</ul>' if meta else ''}
  {code_html}
  <div class="cpn__actions"><a class="gs-btn gs-btn--primary" href="/go/{e(c['id'])}" rel="sponsored nofollow noopener" target="_blank" data-go lang="hi">डील देखें</a>
  <button type="button" class="cpn__report" data-report>Code didn't work?</button></div>
  <p class="cpn__msg" role="status" aria-live="polite"></p>{terms}
</article>"""


def listing(coupons, brands, today):
    return "\n".join(card(c, brands.get(c["brand"], {}), today) for c in coupons)


def page_html(*, path, title, desc, h1, lede, crumbs, coupons, brands, nav, today, robots, filters="", site, extra=""):
    items = listing(coupons, brands, today)
    lds = [L.crumbs_ld(crumbs, path)]
    if coupons and not robots:
        lds.append({"@context": "https://schema.org", "@type": "ItemList", "name": h1,
                    "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": c["title"],
                                         "url": f"{L.SITE_URL}{path}#c-{c['id']}"} for i, c in enumerate(coupons)]})
    if coupons:
        main = f"""{filters}
  <h2 class="vh">Live offers</h2>
  <div class="cpn-grid" data-cpn-list>{items}</div>
  <p class="cpn-empty" data-cpn-none hidden>No coupon matches your search.</p>"""
    else:
        main = """<div class="cpn-emptystate"><h2>No live coupons yet</h2>
  <p>We only list coupons approved by the brand or an affiliate network, and we check each one before it appears here.
  None are live yet. Meanwhile, browse our <a href="/picks.html">hand-checked picks</a> or get new offers first on
  <a href="https://t.me/goingsocial">Telegram</a>.</p></div>"""
    body = f"""<div class="gs-container">{L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">Coupons &amp; deals</p><h1 class="gs-display">{h1}</h1>
  <p>{e(lede)}</p></div>
  {main}
  {extra}
  <p class="cpn-disclosure">{e(DISCLOSURE)} <a href="/affiliate-disclosure.html">Affiliate disclosure</a></p></div>"""
    head_more = f'\n<script defer src="/assets/coupons.js?v={asset_v(site)}"></script>'
    return L.page(title=title, desc=desc, path=path, body=body, nav=nav, active="/coupons.html", robots=robots,
                  lds=lds, head_more=head_more, site=site)


# Existing buying guides by coupon category (internal links from coupon pages; only linked if the file exists).
GUIDES = {"electronics": [("Budget earbuds, smartwatches & power banks", "guides/budget-earbuds-smartwatches-power-banks.html")],
          "home-kitchen": [("Kitchen essentials for a new home", "guides/kitchen-essentials-for-new-homes.html")]}
HOW_TO = ("<ol><li>Click <b>डील देखें</b>: the brand's site opens through our affiliate link.</li>"
          "<li>Add the products you want to your cart.</li>"
          "<li>If the offer has a code, use <b>Copy code</b> here and paste it in the coupon / promo code box at checkout.</li>"
          "<li>Check the discount is applied before you pay. Offers without a code apply on the brand's site.</li></ol>")


def offer_types(items):
    codes = sum(1 for c in items if c.get("code") and c.get("type") in ("code", "tracking_code"))
    deals = len(items) - codes
    parts = ([f"{codes} coupon code{'s' if codes != 1 else ''}"] if codes else []) + ([f"{deals} deal{'s' if deals != 1 else ''}"] if deals else [])
    return " and ".join(parts) or "no offers"


def last_updated(items):
    stamps = [str(c.get("verified_at") or c.get("updated_at") or "")[:10] for c in items]
    stamps = [x for x in stamps if x]
    return max(stamps) if stamps else ""


def section(title, inner):
    return f'<section class="cpn-section"><h2>{e(title)}</h2>{inner}</section>'


def link_list(rows):
    return "<ul class=\"cpn-links\">" + "".join(f'<li><a href="/{e(h)}">{e(t)}</a>{e(x)}</li>' for t, h, x in rows) + "</ul>"


def guides_for(cats, site):
    rows = []
    for k in cats:
        for t, h in GUIDES.get(k, []):
            if (Path(site) / h).exists() and (t, h, "") not in rows:
                rows.append((t, h, ""))
    return rows


def brand_extra(name, items, live, brands, site, slug):
    cats = sorted({c["category"] for c in items})
    nets = sorted({c.get("network") or "" for c in items} - {""})
    upd = last_updated(items)
    about = (f"<p>{e(name)} currently has {e(offer_types(items))} live on Going Social Deals"
             + (f", supplied through {e(', '.join(n.title() for n in nets))}" if nets else "")
             + (f". Last checked {e(upd)}." if upd else ".") + "</p>")
    terms = [c for c in items if c.get("terms")]
    terms_html = ("<ul>" + "".join(f"<li><b>{e(c['title'])}</b>: {e(c['terms'])}</li>" for c in terms) + "</ul>") if terms else \
        f"<p>Terms are set by {e(name)}; check the offer on {e(name)}'s site before you pay.</p>"
    related = sorted({c["brand"] for c in live if c["category"] in cats and c["brand"] != slug})
    rel_rows = [(brands.get(b, {}).get("name", b) + " coupons", f"coupons/{b}.html", "") for b in related
                if (Path(site) / "coupons" / f"{b}.html").exists()]
    cat_rows = [(cl.CATEGORIES[k] + " coupons", f"coupons/{k}.html", "") for k in cats
                if k != "other" and (Path(site) / "coupons" / f"{k}.html").exists()]
    faq = [(f"How many {name} coupons are live right now?", f"{offer_types(items).capitalize()}, listed above."),
           (f"Where do these {name} offers come from?",
            f"From {name}'s affiliate programme" + (f" on {', '.join(n.title() for n in nets)}" if nets else "")
            + ". We only list offers the brand or network supplies for our site."),
           ("Do I need a code?", "Offers marked “Code” need the code at checkout; offers marked “Deal” apply on the brand's site.")]
    if any(c.get("expiry_date") for c in items):
        faq.append(("When do these offers end?", "Each card shows its end date; expired offers are removed automatically."))
    else:
        faq.append(("When do these offers end?", f"{name} has not published end dates for these offers; we remove any offer "
                                                "the network stops supplying."))
    faq_html = "".join(f"<details><summary>{e(q)}</summary><p>{e(a)}</p></details>" for q, a in faq)
    out = section(f"About {name} offers", about) + section("How to use a coupon code", HOW_TO) + \
        section(f"{name} offer terms", terms_html)
    if rel_rows or cat_rows:
        out += section("Related coupons", link_list(cat_rows + rel_rows))
    g = guides_for(cats, site)
    if g:
        out += section("Buying guides", link_list(g))
    return out + section("Questions", faq_html)


def category_extra(key, items, brands, site):
    by = {}
    for c in items:
        by.setdefault(c["brand"], []).append(c)
    rows = [(brands.get(b, {}).get("name", b) + " coupons", f"coupons/{b}.html", f" ({offer_types(v)})")
            for b, v in sorted(by.items()) if (Path(site) / "coupons" / f"{b}.html").exists()]
    out = section(f"{cl.CATEGORIES[key]} brands with live offers", link_list(rows)) if rows else ""
    out += section("How to use a coupon code", HOW_TO)
    g = guides_for([key], site)
    return out + (section("Buying guides", link_list(g)) if g else "")


def hub_extra(live, brands, site):
    cats = sorted({c["category"] for c in live} - {"other"})
    cat_rows = [(cl.CATEGORIES[k], f"coupons/{k}.html", "") for k in cats if (Path(site) / "coupons" / f"{k}.html").exists()]
    by = sorted({c["brand"] for c in live})
    brand_rows = [(brands.get(b, {}).get("name", b), f"coupons/{b}.html", "") for b in by
                  if (Path(site) / "coupons" / f"{b}.html").exists()]
    out = (section("Browse by category", link_list(cat_rows)) if cat_rows else "") + \
        (section("Browse by brand", link_list(brand_rows)) if brand_rows else "")
    return out + (section("How to use a coupon code", HOW_TO) if live else "")


def filters_html(coupons, current=None):
    cats = sorted({c["category"] for c in coupons})
    on = ' class="is-on" aria-current="page"'
    chips = "".join(f'<a{on if k == current else ""} href="/coupons/{k}.html">{e(cl.CATEGORIES[k])}</a>'
                    for k in cats if k != "other")
    return f"""<div class="cpn-filters"><label class="cpn-search"><span class="vh">Search coupons</span>
  <input type="search" placeholder="Search by brand or offer" data-cpn-search autocomplete="off"></label>
  {f'<div class="gs-quick">{chips}</div>' if chips else ''}</div>"""


def build(site, nav, db=None, today=None):
    """Write coupon pages; return the list of sitemap paths (indexable pages only)."""
    site = Path(site)
    today = today or dt.date.today()
    db = db if db is not None else cl.load()
    live = cl.live_coupons(db, today)
    brands = cl.by_id(db, "brands", "slug")
    sitemap, written = [], set()
    sub = site / "coupons"
    sub.mkdir(exist_ok=True)
    groups = {}
    for c in live:
        groups.setdefault(("cat", c["category"]), []).append(c)
        groups.setdefault(("brand", c["brand"]), []).append(c)
    plan = []
    for (kind, key), items in sorted(groups.items()):
        if kind == "cat" and key == "other":
            continue
        fname = f"{key}.html"
        if fname in written:  # a brand slug equal to a category slug: category wins
            continue
        written.add(fname)
        plan.append((kind, key, items, fname))
    for _ in range(2):  # pass 1 creates every file, pass 2 fills cross-links that check the files exist
        for kind, key, items, fname in plan:
            name = cl.CATEGORIES[key] if kind == "cat" else brands.get(key, {}).get("name", key)
            robots = None if len(items) >= MIN_INDEXABLE else "noindex, follow"
            path = f"/coupons/{fname}"
            if kind == "cat":
                bnames = sorted({brands.get(c["brand"], {}).get("name", c["brand"]) for c in items})
                title = f"{name} coupons & deals in India | Going Social Deals"
                desc = (f"{offer_types(items).capitalize()} for {name.lower()} from {', '.join(bnames[:4])}"
                        f"{' and more' if len(bnames) > 4 else ''}, supplied by brands and affiliate networks.")
                lede = f"Live {name.lower()} coupons and deals, checked before listing."
                extra = category_extra(key, items, brands, site)
            else:
                title = f"{name} coupons & offers in India | Going Social Deals"
                desc = (f"{offer_types(items).capitalize()} from {name}, supplied by its affiliate programme: "
                        f"how to use them, terms and related offers.")
                lede = f"Live {name} coupons and deals from {name}'s affiliate programme, checked before listing."
                extra = brand_extra(name, items, live, brands, site, key)
            (sub / fname).write_text(page_html(
                path=path, title=title, desc=desc[:158], h1=e(f"{name} coupons"), lede=lede,
                crumbs=[("Home", "/"), ("Coupons", "/coupons.html"), (name, None)],
                coupons=items, brands=brands, nav=nav, today=today, robots=robots,
                filters=filters_html(live, key if kind == "cat" else None), site=site, extra=extra))
    for kind, key, items, fname in plan:
        if len(items) >= MIN_INDEXABLE:
            sitemap.append(f"coupons/{fname}")
    for f in sub.glob("*.html"):  # coupons that went away: remove their pages
        if f.name not in written:
            f.unlink()
    root_robots = None if live else "noindex, follow"
    (site / "coupons.html").write_text(page_html(
        path="/coupons.html", title="Coupons & deals from Indian brands | Going Social Deals",
        desc="Verified coupons and deals from Indian brands, supplied by the brand or affiliate network and checked before listing.",
        h1="Coupons &amp; <em>deals</em>",
        lede="Codes and offers supplied by brands and affiliate networks, checked before they appear here. Terms are set by the brand.",
        crumbs=[("Home", "/"), ("Coupons", None)], coupons=live, brands=brands, nav=nav, today=today,
        robots=root_robots, filters=filters_html(live), site=site, extra=hub_extra(live, brands, site)))
    if live:
        sitemap.insert(0, "coupons.html")
    return sitemap
