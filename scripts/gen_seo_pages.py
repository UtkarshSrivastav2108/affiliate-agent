#!/usr/bin/env python3
"""Generate SEO/GEO pages for deals-site. Only writes NEW files."""
import json, html, sys
from pathlib import Path

ROOT = Path("/Users/utkarshsrivastav/GoingSocial/affiliate-agent")
SITE = ROOT / "deals-site"
BASE = "https://goingsocial-deals.netlify.app"
TAG = "formlessrealm-21"  # fallback; the web tracking ID wins when configured (see below)
UPDATED_ISO = "2026-11-29"
UPDATED_TXT = "29 Nov 2026"

PRODUCTS = {p["asin"]: p for p in json.load(open(ROOT / "data/products.json"))}
E = html.escape
sys.path.insert(0, str(ROOT / "scripts"))
import product_images  # noqa: E402  (same image resolver as build_site product cards)

def link(asin):
    p = PRODUCTS[asin]
    assert p["store"] == "amazon", asin
    import gs_common as _gs  # website channel tracking ID (AMAZON_TAG_WEB), else the main Store ID
    return f"https://www.amazon.in/dp/{asin}?tag={_gs.amazon_tag('web') or TAG}"

TG_SVG = ('<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M21.9 4.3 18.7 19.4c-.2 1-.9 1.3-1.7.8l-4.8-3.5-2.3 2.2c-.3.3-.5.5-1 .5l.3-4.9 8.9-8c.4-.3-.1-.5-.6-.2L6.5 13.2 1.8 11.7c-1-.3-1-1 .2-1.5L20.6 3c.9-.3 1.6.2 1.3 1.3Z"/></svg>')

CSS = r"""
  :root {
    --pink:#e9008a; --purple:#a83ba8; --blue:#24aae0;
    --grad:linear-gradient(100deg,var(--pink) 0%,var(--purple) 50%,var(--blue) 100%);
    --grad-ink:linear-gradient(100deg,#d4007e 0%,#9b35a0 50%,#1580b5 100%);
    --grad-text:var(--grad-ink);
    --bg:#fbf9fc; --surface:#ffffff; --text:#17131c; --muted:#5d5866; --line:#ebe6ef;
    --link:#c20073; --chip:#f6eef6;
  }
  @media (prefers-color-scheme: dark) {
    :root:not([data-theme="light"]) {
      --bg:#0f0d13; --surface:#18151e; --text:#f4f1f7; --muted:#a69fb0; --line:#2a2531;
      --link:#ff5cb4; --chip:#221c29; --grad-text:var(--grad);
    }
  }
  :root[data-theme="dark"] {
    --bg:#0f0d13; --surface:#18151e; --text:#f4f1f7; --muted:#a69fb0; --line:#2a2531;
    --link:#ff5cb4; --chip:#221c29; --grad-text:var(--grad);
  }
  * { box-sizing:border-box; }
  html { -webkit-text-size-adjust:100%; }
  body { margin:0; background:var(--bg); color:var(--text);
    font:16px/1.6 "Plus Jakarta Sans",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; overflow-wrap:break-word; }
  a { color:var(--link); }
  .wrap { max-width:1080px; margin:0 auto; padding:0 16px; }
  .narrow { max-width:760px; }

  header { position:sticky; top:0; z-index:10; background:color-mix(in srgb,var(--bg) 85%,transparent);
    backdrop-filter:saturate(1.4) blur(10px); -webkit-backdrop-filter:saturate(1.4) blur(10px);
    border-bottom:1px solid var(--line); }
  .bar { display:flex; align-items:center; justify-content:space-between; height:64px; gap:12px; }
  .brand { display:flex; align-items:center; gap:10px; text-decoration:none; color:var(--text); font-weight:700; }
  .brand img { width:36px; height:auto; display:block; flex:none; }
  .brand-name { white-space:nowrap; }

  .btn { display:inline-flex; align-items:center; justify-content:center; gap:8px; border-radius:999px; padding:12px 20px;
    font-weight:700; font-size:15px; text-decoration:none; white-space:nowrap; transition:transform .15s ease, box-shadow .15s ease; }
  .btn:active { transform:scale(.98); }
  .btn-primary { background:var(--grad-ink); color:#fff; box-shadow:0 6px 20px -8px rgba(233,0,138,.55); }
  .btn-primary:hover { box-shadow:0 10px 26px -8px rgba(233,0,138,.7); }
  .btn-ghost { color:var(--text); box-shadow:inset 0 0 0 1.5px var(--line); }
  .btn svg { width:18px; height:18px; flex:none; }
  .bar .btn { padding:9px 16px; font-size:14px; }

  .crumbs { font-size:13px; color:var(--muted); margin:28px 0 0; }
  .crumbs a { color:var(--muted); }
  .crumbs ol { list-style:none; padding:0; margin:0; display:flex; flex-wrap:wrap; gap:6px; }
  .crumbs li + li::before { content:"›"; margin-right:6px; }
  h1 { font-size:clamp(2rem,5.5vw,3.2rem); line-height:1.1; letter-spacing:-.025em; margin:16px 0 14px; font-weight:800; }
  .grad-text { background:var(--grad-text); -webkit-background-clip:text; background-clip:text; color:transparent; }
  .lede { font-size:clamp(1.05rem,2.2vw,1.15rem); color:var(--muted); max-width:62ch; margin:0 0 14px; }
  .meta { font-size:13px; color:var(--muted); margin:0 0 8px; }
  h2 { font-size:clamp(1.35rem,3.2vw,1.75rem); letter-spacing:-.02em; margin:44px 0 12px; line-height:1.25; }
  h3 { line-height:1.35; }
  .prose p, .prose li { max-width:68ch; }
  .prose ul, .prose ol { padding-left:22px; }
  .prose li { margin-bottom:8px; }

  .qa-table { width:100%; border-collapse:separate; border-spacing:0; background:var(--surface); border-radius:16px;
    box-shadow:0 0 0 1px var(--line); overflow:hidden; font-size:15px; }
  .qa-table caption { text-align:left; font-size:13px; color:var(--muted); padding:0 0 8px; caption-side:top; }
  .qa-table th, .qa-table td { text-align:left; vertical-align:top; padding:12px 14px; border-bottom:1px solid var(--line); }
  .qa-table thead th { background:var(--chip); font-size:13px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); }
  .qa-table tbody tr:last-child th, .qa-table tbody tr:last-child td { border-bottom:0; }
  .qa-table tbody th { font-weight:700; width:32%; }
  .qa-table tbody th a { color:var(--text); text-decoration-color:var(--line); }

  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(260px,1fr)); gap:14px; }
  .card { background:var(--surface); border-radius:16px; padding:18px; box-shadow:0 0 0 1px var(--line);
    display:flex; flex-direction:column; gap:8px; scroll-margin-top:84px; }
  .tag { align-self:flex-start; font-size:12px; font-weight:600; color:var(--muted); background:var(--chip); padding:3px 10px; border-radius:999px; }
  .card h3 { font-size:16px; margin:2px 0 0; }
  .card p { font-size:14px; color:var(--muted); margin:0; flex:1; }
  .card .btn { margin-top:6px; }

  .faq details { background:var(--surface); border-radius:14px; box-shadow:0 0 0 1px var(--line); margin-bottom:10px; }
  .faq summary { cursor:pointer; padding:14px 16px; font-weight:700; list-style:none; display:flex; justify-content:space-between; gap:12px; }
  .faq summary::-webkit-details-marker { display:none; }
  .faq summary::after { content:"+"; font-weight:800; color:var(--muted); flex:none; }
  .faq details[open] summary::after { content:"–"; }
  .faq details p { margin:0; padding:0 16px 16px; color:var(--muted); }

  .callout { background:var(--chip); border-radius:14px; padding:14px 16px; margin:20px 0; font-size:15px; }
  .callout b { color:var(--text); }

  .band { margin-top:48px; border-radius:24px; padding:36px 28px; background:var(--grad-ink); color:#fff; display:flex; flex-wrap:wrap;
    align-items:center; justify-content:space-between; gap:20px; }
  .band h2 { color:#fff; margin:0 0 6px; }
  .band p { margin:0; opacity:.92; max-width:46ch; }
  .band .btn { background:#fff; color:#17131c; }

  .note { font-size:13px; color:var(--muted); margin:24px 0 0; }
  footer { margin-top:56px; padding:32px 0 48px; color:var(--muted); font-size:14px; border-top:1px solid var(--line); }
  footer p { margin:0 0 8px; max-width:80ch; }

  @media (max-width:560px) {
    .bar .btn .long { display:none; }
    .brand { font-size:15px; gap:8px; }
    .brand img { width:32px; }
    .band { padding:28px 20px; }
    .band .btn { flex:1 1 100%; }
    .qa-table, .qa-table tbody, .qa-table tr, .qa-table th, .qa-table td { display:block; width:auto; }
    .qa-table caption { display:block; padding:12px 14px 4px; border-bottom:1px solid var(--line); }
    .qa-table thead { position:absolute; width:1px; height:1px; overflow:hidden; clip:rect(0 0 0 0); }
    .qa-table tbody tr { padding:12px 14px; border-bottom:1px solid var(--line); }
    .qa-table tbody tr:last-child { border-bottom:0; }
    .qa-table tbody th, .qa-table tbody td { padding:2px 0; border:0; width:auto; }
    .qa-table tbody th { font-size:16px; margin-bottom:4px; }
    .qa-table td::before { content:attr(data-label) ": "; font-weight:700; color:var(--text); }
    .qa-table td { color:var(--muted); }
  }
  @media (prefers-reduced-motion: reduce) { * { transition:none !important; } }
"""

FOOTER = """<footer>
  <div class="wrap">
    <p>Links on this page are affiliate links. We may earn a commission at no extra cost to you. As an Amazon Associate we earn from qualifying purchases. Prices and availability change often; always check the store page before buying.</p>
    <p>© 2026 Going Social · <a href="/">Home</a> · <a href="/picks.html">All picks</a> · <a href="/devotional.html">Devotional</a> · <a href="/home-decor.html">Home decor</a> · <a href="/electronics.html">Electronics</a> · <a href="/home-kitchen.html">Home &amp; kitchen</a> · <a href="/grooming.html">Grooming</a> · <a href="/car.html">Car</a> · <a href="/privacy.html">Privacy policy</a></p>
    <p>Guides &amp; tools: <a href="/guides/shiva-paintings-for-home.html">Shiva paintings</a> · <a href="/guides/budget-earbuds-smartwatches-power-banks.html">Earbuds, watches &amp; power banks</a> · <a href="/guides/kitchen-essentials-for-new-homes.html">New-home kitchen</a> · <a href="/fake-discount-guide.html">Spot fake discounts</a> · <a href="/bank-offer-calculator.html">Bank offer calculator</a></p>
  </div>
</footer>"""

BAND = f"""<div class="band">
    <div>
      <h2>Get new picks on Telegram</h2>
      <p>We post new picks and price drops on our Telegram channel first. It's free, and you can leave any time.</p>
    </div>
    <a class="btn" href="https://t.me/goingsocial" target="_blank" rel="noopener">{TG_SVG} Join @goingsocial</a>
  </div>"""

def jsonld(obj):
    return '<script type="application/ld+json">\n' + json.dumps(obj, ensure_ascii=False, indent=1) + "\n</script>"

def crumbs_ld(path, name):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Home", "item": BASE + "/"},
        {"@type": "ListItem", "position": 2, "name": name, "item": BASE + "/" + path}]}

def article_ld(path, title, desc):
    org = {"@type": "Organization", "name": "Going Social", "url": BASE + "/",
           "logo": {"@type": "ImageObject", "url": BASE + "/apple-touch-icon.png"}}
    return {"@context": "https://schema.org", "@type": "Article", "headline": title, "description": desc,
            "datePublished": UPDATED_ISO, "dateModified": UPDATED_ISO, "author": org, "publisher": org,
            "mainEntityOfPage": BASE + "/" + path, "inLanguage": "en-IN"}

def faq_ld(faqs):
    return {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}

def faq_html(faqs, heading="Frequently asked questions"):
    items = "\n".join(f"    <details><summary>{E(q)}</summary><p>{E(a)}</p></details>" for q, a in faqs)
    return f'<section class="faq" aria-labelledby="faq-h"><h2 id="faq-h">{heading}</h2>\n{items}\n  </section>'

def page(path, title, desc, crumb_name, h1, lede, body, lds, extra_css="", script=""):
    canonical = BASE + "/" + path
    return f"""<!doctype html>
<html lang="en-IN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/favicon-32.png?v=2">
<link rel="icon" type="image/png" sizes="192x192" href="/icon.png?v=2">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="article">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{BASE}/apple-touch-icon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>{CSS}{extra_css}</style>
{chr(10).join(jsonld(x) for x in lds)}
</head>
<body>
<header>
  <div class="wrap bar">
    <a class="brand" href="/" aria-label="Going Social Deals home">
      <img src="/logo.png" alt="" width="36" height="29">
      <span class="brand-name">Going Social Deals</span>
    </a>
    <a class="btn btn-primary" href="https://t.me/goingsocial" target="_blank" rel="noopener" aria-label="Join our Telegram channel">
      {TG_SVG}
      <span>Join<span class="long"> Telegram</span></span>
    </a>
  </div>
</header>

<main class="wrap">
  <nav class="crumbs" aria-label="Breadcrumb"><ol><li><a href="/">Home</a></li><li aria-current="page">{E(crumb_name)}</li></ol></nav>
  <h1>{h1}</h1>
  <p class="lede">{lede}</p>
  <p class="meta">Updated {UPDATED_TXT} · By the Going Social team</p>
{body}
  {BAND}
</main>

{FOOTER}
{script}
</body>
</html>
"""

# ---------------------------------------------------------------- guides
def guide(path, title, desc, crumb, h1, lede, intro_html, rows, choose_html, cards_html, faqs, after_cards=""):
    table_rows = "\n".join(
        f'      <tr><th scope="row"><a href="#p-{a}">{E(name)}</a></th><td data-label="Best for">{E(best)}</td><td data-label="Why it\'s on the list">{E(why)}</td></tr>'
        for a, name, best, why in rows)
    for a, *_ in rows:
        assert a in PRODUCTS, a
    body = f"""  <p class="meta">Contains affiliate links. Prices change daily, so we link to Amazon for today's price.</p>
  <div class="prose">
{intro_html}
  </div>

  <h2 id="quick-answer">Quick answer</h2>
  <table class="qa-table">
    <caption>Our shortlist, from the products we currently list</caption>
    <thead><tr><th scope="col">Product</th><th scope="col">Best for</th><th scope="col">Why it's on the list</th></tr></thead>
    <tbody>
{table_rows}
    </tbody>
  </table>

  <div class="prose">
{choose_html}
  </div>

{cards_html}
{after_cards}
  {faq_html(faqs)}
  <p class="note">Specs mentioned on this page are as listed by the brands on Amazon India. Prices and availability change often; check the store page before buying.</p>"""
    lds = [article_ld(path, title.split(" | ")[0], desc), crumbs_ld(path, crumb), faq_ld(faqs)]
    return page(path, title, desc, crumb, h1, lede, body, lds)

def cards(heading, items, hid, rows):
    names = {r[0]: r[1] for r in rows}
    out = [f'  <h2 id="{hid}">{heading}</h2>', '  <div class="grid">']
    for asin, tag, text in items:
        assert asin in PRODUCTS, asin
        img = product_images.resolve(PRODUCTS[asin], write=False)[0]
        if not img:
            continue  # no valid image: card not shown (reports/missing-images.md)
        out.append(f"""    <article class="card" id="p-{asin}">
      {product_images.media_html(img, names[asin])}
      <span class="tag">{E(tag)}</span>
      <h3>{E(names[asin])}</h3>
      <p>{text}</p>
      <a class="btn btn-primary" href="{link(asin)}" target="_blank" rel="sponsored nofollow noopener" aria-label="Check price of {E(names[asin])} on Amazon">Check price on Amazon</a>
    </article>""")
    out.append("  </div>")
    return "\n".join(out)

def T(asin):
    return PRODUCTS[asin]["title"]

# ---- 1. Shiva paintings
shiva_rows = [
    ("B0CHWFS59C", "SAF Framed Lord Shiva Canvas, 24×24 in (CR-273)", "A square spot above a sofa or pooja unit", "Wooden frame, ready to hang; 24×24 inches suits most medium walls."),
    ("B0CHWD6M18", "SAF Framed Lord Shiva Canvas, 24×24 in (CR-272)", "The same spot, if you prefer this artwork", "Same size and frame as CR-273 with a different design; the two work as a pair."),
    ("B07PNJGH6Q", "Tamatina Shiva Mahadev Large Canvas Painting", "A big empty wall in the hall or drawing room", "Sold as a large statement painting for the main wall."),
    ("B0CHN76Y2H", "Sikhash Lord Shiva Canvas, Unframed, 27×15 in", "Wide, low spaces, or choosing your own frame", "Landscape shape fits above a TV unit or bed; unframed."),
    ("B0D9KB25P5", "Shiva The Protector Mahadev Statue, 12.7 cm", "Car dashboard, desk or small shelf", "A small Mahadev idol for places a painting won't fit."),
    ("B09MMFCCX2", "Aura Spiritual Trishul Om Mahadev Keychain", "A small gift or return gift", "Metal keyring with trishul, Om and swastika motifs."),
]
shiva_intro = """    <p>Most people buy a Mahadev painting for one of three places: the main wall of the living room, the pooja corner, or as a griha pravesh (housewarming) gift. The right pick depends less on the artwork and more on the wall: how wide it is, what sits under it, and whether you want something ready to hang.</p>
    <p>Below is our shortlist of Lord Shiva canvas paintings, plus two small Mahadev items people often buy with them. Everything here comes from the products we already list, all of them well rated by buyers on Amazon.</p>"""
shiva_choose = """    <h2>How to choose</h2>
    <ul>
      <li><b>Measure the wall.</b> A painting looks balanced when it covers about half to two-thirds of the width of the furniture below it. Above a three-seater sofa, one 24×24 inch frame can look small; a pair of SAF frames or the large Tamatina canvas fills the space better.</li>
      <li><b>Framed or unframed.</b> The SAF paintings arrive framed. The Sikhash canvas needs a local framer, which takes a few extra days but lets you match your furniture.</li>
      <li><b>Match the shape.</b> Square suits pooja units and narrow walls; a wide landscape print suits the space above a TV unit or bed.</li>
      <li><b>Check buyer photos.</b> Canvas colours can look different in a real room. CR-272 and CR-273 are different artworks, so look at photos of the one you pick.</li>
      <li><b>Placement.</b> Many families prefer the north-east of the home, traditionally linked with Shiva, and keep devotional art away from bathrooms and shoe racks. Customs vary, so follow your family's practice.</li>
    </ul>"""
shiva_cards = cards("Shiva paintings we list", [
    ("B0CHWFS59C", "Framed · 24×24 in", "The easiest option if you don't want to deal with framing."),
    ("B0CHWD6M18", "Framed · 24×24 in", "Hang it alone, or next to CR-273 to fill a wider wall."),
    ("B07PNJGH6Q", "Large canvas", "One statement piece instead of several small frames. Check the listing for exact dimensions."),
    ("B0CHN76Y2H", "Unframed · 27×15 in", "A modern-art print in a wide format. Budget for local framing."),
], "paintings", shiva_rows)
shiva_cards += "\n\n" + cards("Also popular: Mahadev idols and keychains", [
    ("B0D9KB25P5", "Car dashboard idol", "A 12.7 cm Lord Shiva statue for the dashboard or a work desk."),
    ("B09MMFCCX2", "Keychain", "A multicolour metal keyring; an easy add-on to a painting gift."),
], "also-popular", shiva_rows)
shiva_after = """  <p class="note">Looking for Hanuman or Ganesha idols for the car? See our <a href="/devotional.html">devotional picks</a> and <a href="/car.html">car page</a>.</p>"""
shiva_faqs = [
    ("Which direction should a Shiva painting face at home?",
     "There is no single rule. Many families keep Shiva images in the north-east (Ishaan) part of the home, which is traditionally linked with Shiva, and away from bathrooms. Follow your family's practice."),
    ("What size Shiva painting works for a living room?",
     "24×24 inches suits a medium wall or the space above a pooja unit. For a wide wall above a sofa, use one large canvas or a pair of frames covering half to two-thirds of the sofa's width."),
    ("Is a Shiva painting a good housewarming gift?",
     "It is a common griha pravesh gift. If you're unsure about the family's wall space, a small Mahadev idol or keychain is an easier choice."),
    ("Why don't you show prices?",
     "Amazon prices change often, sometimes several times a day. Tap the button on any product to see today's price."),
]

# ---- 2. Electronics
elec_rows = [
    ("B09N3XMZ5F", "boAt Airdopes 141", "A first pair of true wireless earbuds", "boAt lists up to 42 hours total playtime with the case and IPX4 splash resistance."),
    ("B0F7Y67F6C", "boAt Rockerz 113 Neckband", "Long days, workouts, people who lose earbuds", "Can't drop out of a pocket; boAt lists 40 hours battery and fast charging."),
    ("B0B58DXJ7J", "boAt Rockerz 330ANC Neckband", "Noisy bus, metro or office commutes", "The only pick here with active noise cancellation."),
    ("B0CQRQK8L8", "Noise ColorFit Pulse 3", "A simple watch for calls and notifications", "1.96-inch display and Bluetooth calling."),
    ("B0BVR7PGQ7", "Noise ColorFit Ultra 3", "A smarter-looking everyday watch", "Same screen size with AMOLED and a metal body."),
    ("B0CTQ9CZ1N", "Ambrane 10000mAh Power Bank (22.5W)", "Keeping one phone charged all day", "22.5W fast charging and a USB Type-C port."),
    ("B0CVRXDBFN", "Ambrane Stylo 10 Slim Power Bank", "A pocket or small bag", "Slimmer 10000mAh model with a Type-C cable included."),
    ("B0FMRKSLJY", "boAt 65W Type-C to Type-C Cable", "A spare cable for phone or power bank", "Nylon-braided, rated for 65W."),
]
elec_intro = """    <p>Earbuds, smartwatches and power banks are the gadgets people in India buy most often, and the hardest to compare: every earbud claims huge playtime, every watch has a "big display", every power bank says "fast charging". This guide explains what actually separates the options we list.</p>
    <p>All eight come from the value brands boAt, Noise and Ambrane and were well rated by buyers on Amazon when we added them. Battery and feature figures are the brands' own listed numbers, not our measurements.</p>"""
elec_choose = """    <h2>What to check before you buy</h2>
    <ul>
      <li><b>Earbuds or neckband.</b> True wireless earbuds are the most compact; their headline playtime includes recharges from the case, so check the per-charge figure. Neckbands stay around your neck, which makes them hard to lose.</li>
      <li><b>Noise cancellation.</b> Worth it for loud commutes. ANC cuts steady sounds like engines and fans, not voices.</li>
      <li><b>Calling smartwatches.</b> You talk through the watch, but the call runs on your phone over Bluetooth, so keep it nearby. These are not SIM watches, and health readings are for fitness tracking, not medical use.</li>
      <li><b>Power bank capacity.</b> 10000mAh is the rated figure; conversion losses mean most phones get about one to two full charges.</li>
      <li><b>Fast charging.</b> 22.5W works only if your phone supports a compatible standard. An old or thin cable can also slow charging, which is where a 65W USB-C cable helps.</li>
    </ul>"""
elec_cards = cards("The products, in short", [
    ("B09N3XMZ5F", "Earbuds", "A sensible first pair for music and calls. IPX4 means splash resistant, not waterproof."),
    ("B0F7Y67F6C", "Neckband", "For all-day listening without charging a case."),
    ("B0B58DXJ7J", "Neckband · ANC", "Pick it over the Rockerz 113 if you commute by bus, metro or train daily."),
    ("B0CQRQK8L8", "Smartwatch", "Notifications, calls from the wrist and basic fitness tracking."),
    ("B0BVR7PGQ7", "Smartwatch", "For people who want the watch to look less like a gadget."),
    ("B0CTQ9CZ1N", "Power bank", "Enough for a long day out or a short trip."),
    ("B0CVRXDBFN", "Power bank · slim", "Choose it if pocket size matters most."),
    ("B0FMRKSLJY", "Cable", "A useful spare to pair with either power bank."),
], "products", elec_rows)
elec_after = """  <p class="note">Need a speaker or a keyboard and mouse? See all our <a href="/electronics.html">electronics picks</a>.</p>"""
elec_faqs = [
    ("Are boAt Airdopes 141 waterproof?",
     "No. They are listed as IPX4, meaning resistant to sweat and splashes. Don't wear them in the shower or while swimming."),
    ("Can I carry a 10000mAh power bank on a flight in India?",
     "Generally yes, in your cabin bag; power banks are not allowed in checked-in baggage. Airlines can set their own rules on using them during the flight, so check before you fly."),
    ("Do Noise calling smartwatches work without a phone?",
     "Calling needs your phone within Bluetooth range. Basics such as time and step counting work on the watch alone."),
    ("Will a 22.5W power bank fast-charge my phone?",
     "Only if your phone supports a compatible fast-charging standard. Otherwise it still charges, at normal speed."),
]

# ---- 3. Kitchen
kit_rows = [
    ("B07WMS7TWB", "Pigeon Amaze Plus Electric Kettle 1.5 L", "Tea and hot water from day one", "Stainless steel kettle with auto shut-off."),
    ("B0756K5DYZ", "Prestige Iris 750W Mixer Grinder", "Daily chutneys, masalas and batter", "Three steel jars plus a juicer jar."),
    ("B0FDKKLYWV", "Prestige Astra 750W Mixer Grinder, 5 Jars", "Bigger families who want more jars", "Five jars, including a juicer jar."),
    ("B0BPCQBCNP", "CELLO Diamond Containers, Set of 24", "Stocking a pantry from scratch", "24 lidded containers in one box."),
    ("B0FTZB3N91", "CELLO Airlock Canister Set of 6", "Tea, sugar and snacks in humid weather", "Airtight canisters in mixed sizes."),
    ("B01LWYDEQ7", "Pigeon Mini Handy Chopper", "Onions, chillies and garlic without a knife", "Pull-cord chopper with three blades; no electricity."),
    ("B083KGR7BC", "MILTON Steel On 5-Tier Tiffin", "A full office lunch", "Five insulated steel containers, 1.8 L total."),
    ("B01HWCNXXO", "Wipro 9W LED Bulbs, Pack of 3", "Empty bulb holders on move-in day", "Three B22 bulbs in cool daylight."),
]
kit_intro = """    <p>The first week in a new home shows up the same gaps: no quick way to boil water, no mixer for chutney or batter, dal and atta still in plastic bags, and empty bulb holders. This checklist covers them with products we already list from brands Indian homes know: Pigeon, Prestige, CELLO, Milton and Wipro, all well rated by buyers on Amazon.</p>
    <p>It isn't a complete kitchen, just the short list that makes the first month easier. Buying a griha pravesh gift? The kettle, storage set and tiffin are safe choices because nobody minds a spare.</p>"""
kit_choose = """    <h2>What to check before you buy</h2>
    <ul>
      <li><b>Plug points.</b> The kettle is rated 1300W and the mixers 750W. Use a proper wall socket, not a thin extension cord, and don't run both from one multi-plug.</li>
      <li><b>Mixer jars.</b> Three jars plus a juicer jar covers most daily cooking. Five jars help if you cook big batches. If you grind batter in large quantities every week, a separate wet grinder may suit you better.</li>
      <li><b>Bulb fitting.</b> Most Indian homes use B22 holders (push and twist); screw-in holders are E27. The Wipro pack is B22.</li>
      <li><b>Storage.</b> Keep sugar, tea and biscuits in airtight canisters during the monsoon, and wash new containers before first use.</li>
      <li><b>Tiffin size.</b> The five-tier Milton holds a full meal. For something lighter, see the Milton Delicious lunch box in our <a href="/home-kitchen.html">home &amp; kitchen picks</a>.</li>
    </ul>"""
kit_cards = cards("The checklist, product by product", [
    ("B07WMS7TWB", "Kettle", "Useful long before the gas connection is sorted."),
    ("B0756K5DYZ", "Mixer grinder", "Covers chutney, masala and small batches of batter."),
    ("B0FDKKLYWV", "Mixer grinder", "Same 750W power as the Iris, with more jar sizes."),
    ("B0BPCQBCNP", "Storage", "Gets dals, rice, poha and snacks out of their packets in one go."),
    ("B0FTZB3N91", "Storage", "For anything that absorbs moisture, such as sugar, tea and coffee."),
    ("B01LWYDEQ7", "Prep", "Handy when you don't want to chop by hand."),
    ("B083KGR7BC", "Tiffin", "Room for dal, sabzi, rice and rotis."),
    ("B01HWCNXXO", "Lighting", "Basic daylight bulbs for the kitchen and other rooms."),
], "products", kit_rows)
kit_cards += "\n\n" + cards("Alternatives we also list", [
    ("B0G1BS4QF4", "Kettle", "Same 1.5-litre capacity and auto shut-off as the Amaze Plus, in matt blue."),
    ("B095SWYF6M", "Smart lighting", "Control from your phone, Alexa or Google Assistant. Most smart bulbs need 2.4 GHz WiFi."),
], "alternatives", [("B0G1BS4QF4", "Pigeon Tesla Electric Kettle 1.5 L", "", ""), ("B095SWYF6M", "Wipro 9W WiFi Smart LED Bulb", "", "")])
kit_faqs = [
    ("What wattage mixer grinder is enough for an Indian kitchen?",
     "750W is the common choice for home cooking and handles chutneys, masalas and small batches of batter."),
    ("Can I boil milk in an electric kettle?",
     "It isn't recommended for standard kettles like these. Milk froths over and burns onto the heating plate. Use the kettle for water."),
    ("Should I buy B22 or E27 LED bulbs?",
     "Check your holders. Most Indian homes use B22 (push and twist); screw-in holders are E27. The Wipro 3-pack we list is B22."),
    ("What should I buy first for a new kitchen?",
     "A kettle, storage containers and bulbs on day one, then a mixer grinder once you start cooking regularly."),
]

# ---------------------------------------------------------------- fake discount guide
fd_faqs = [
    ("Is it legal to sell above MRP in India?",
     "No. Under the Legal Metrology (Packaged Commodities) Rules, a packaged product cannot be sold above its printed MRP. Selling below MRP is allowed, which is why an inflated MRP can make a normal price look like a big discount."),
    ("How do I check if a sale price is real?",
     "Look up the product's price history on a tracker such as Keepa, PriceHistory or BuyHatke and compare the sale price with what it sold for over the last 30 to 90 days."),
    ("Is no-cost EMI really free?",
     "Often not completely. The bank still charges interest, which the seller offsets with a discount, but you may pay GST on that interest plus a processing fee. You may also lose an instant discount that applies only to full payment."),
    ("Where can I complain about misleading discounts in India?",
     "You can call the National Consumer Helpline on 1915 or file a complaint at consumerhelpline.gov.in."),
]
fd_body = """  <div class="prose narrow">
    <p>"Up to 80% off" is printed on half the internet in India. Some of those discounts are real. Many are built on an MRP the product never actually sold at. Here is a practical checklist to tell the difference in a couple of minutes, before you pay.</p>

    <h2>Why "70% off" often isn't</h2>
    <p>MRP is a ceiling, not a price. Indian rules stop sellers from charging <i>above</i> the printed MRP, but nothing stops a brand from printing a high one. If a product has always sold at around 30% of its MRP, a permanent "70% off" tag is just the normal price with a large number crossed out next to it.</p>

    <h2>1. Check the price history</h2>
    <p>This is the single most useful step. Free trackers such as Keepa, PriceHistory and BuyHatke show how a product's price has moved over weeks or months. If the "sale" price matches the usual price over the last 30 to 90 days, there is no deal. Watch for prices that rise before a big sale and then "drop" back.</p>

    <h2>2. Compare what you pay, not the MRP</h2>
    <p>Ignore the struck-out MRP entirely. Compare the final price for the same model on two or three stores and on the brand's own website. The real discount is the gap between today's price and the price it usually sells for, not the gap from the MRP.</p>

    <h2>3. Check who is selling</h2>
    <p>The seller's name appears near the Buy button. Prefer the brand's own store or an established seller, and read the return policy for that seller. A brand-new seller offering a popular product far below everyone else deserves extra caution.</p>

    <h2>4. Read deal badges carefully</h2>
    <p>"Deal of the Day", "Lightning Deal" and countdown timers create urgency, and the same price often returns days later. The Central Consumer Protection Authority's 2023 guidelines on dark patterns specifically name false urgency as a practice platforms should not use. Treat a timer as information, not a reason to hurry.</p>

    <h2>5. Watch the variant price</h2>
    <p>The headline discount may apply only to one colour, size or storage option. After you select the exact variant you want, check the price again. It can be quite different from the price shown when the page first loaded.</p>

    <h2>6. Read reviews of the exact variant</h2>
    <p>Listings often merge reviews across colours, sizes or even older models. Where the store lets you, filter reviews to the variant you are buying, and read the most recent ones, especially the critical ones.</p>

    <h2>7. Do the bank-offer math</h2>
    <p>"10% instant discount" almost always has a cap and often a minimum order value, and some offers apply only on EMI. On a ₹25,000 phone, "10% off up to ₹1,500" saves ₹1,500, which is 6%, not ₹2,500. With no-cost EMI, the interest is offset by a discount, but you may still pay GST on that interest and a processing fee. Our <a href="/bank-offer-calculator.html">bank offer calculator</a> does this math for you.</p>

    <h2>8. Count the whole bill</h2>
    <p>Delivery, handling, platform and cash-on-delivery fees can appear only at checkout. Compare the final payable amount, not the product price. Adding charges late in checkout ("drip pricing") is another practice named in the 2023 dark-pattern guidelines.</p>

    <div class="callout"><b>If something looks misleading:</b> you can call the National Consumer Helpline on 1915 or file a complaint at <a href="https://consumerhelpline.gov.in" target="_blank" rel="noopener">consumerhelpline.gov.in</a>.</div>

    <h2>How we handle this on Going Social</h2>
    <p>We don't print prices or "% off" claims, because they change daily. We list well-rated products and link straight to the store page so you see today's price. Browse <a href="/picks.html">all our picks</a>.</p>
  </div>

  """ + faq_html(fd_faqs)
fd_title = "How to spot fake discounts & inflated MRPs in India"
fd_desc = "A practical checklist for Indian shoppers: spot inflated MRPs, fake sale discounts, misleading deal badges, variant tricks and bank-offer traps before you pay."
fd_page = page("fake-discount-guide.html", fd_title, fd_desc, "Spot fake discounts",
    'How to spot a <span class="grad-text">fake discount</span>',
    "Inflated MRPs, countdown timers and capped bank offers make ordinary prices look like steals. Eight quick checks to see the real deal.",
    fd_body,
    [article_ld("fake-discount-guide.html", "How to spot fake discounts and inflated MRPs in India", fd_desc),
     crumbs_ld("fake-discount-guide.html", "Spot fake discounts"), faq_ld(fd_faqs)])

# ---------------------------------------------------------------- calculator
calc_css = r"""
  .calc { display:grid; grid-template-columns:minmax(0,1.15fr) minmax(0,1fr); gap:20px; align-items:start; margin-top:24px; }
  .panel { background:var(--surface); border-radius:18px; padding:20px; box-shadow:0 0 0 1px var(--line); min-width:0; }
  .panel h2 { margin:0 0 14px; font-size:1.2rem; }
  fieldset { border:0; margin:0 0 18px; padding:0; min-width:0; }
  legend { font-weight:700; padding:0; margin-bottom:10px; }
  .field { margin-bottom:14px; }
  .field label { display:block; font-weight:600; font-size:15px; margin-bottom:6px; }
  .hint { display:block; font-size:13px; color:var(--muted); margin-top:4px; }
  .input { display:flex; align-items:center; background:var(--bg); border-radius:12px; box-shadow:inset 0 0 0 1.5px var(--line); }
  .input:focus-within { box-shadow:inset 0 0 0 2px var(--purple); }
  .input span { padding:0 0 0 12px; color:var(--muted); font-weight:600; }
  .input span.suf { padding:0 12px 0 0; }
  .input input { flex:1; min-width:0; width:100%; border:0; background:transparent; color:var(--text); font:inherit; font-size:16px; padding:12px; outline:none; }
  .two { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1fr); gap:12px; }
  .field { min-width:0; }
  .radios { display:flex; flex-wrap:wrap; gap:8px; }
  .radios label { display:inline-flex; align-items:center; gap:6px; background:var(--chip); padding:8px 12px; border-radius:999px; font-size:14px; font-weight:600; cursor:pointer; }
  .radios input { accent-color:var(--purple); }
  .check { display:flex; align-items:center; gap:8px; font-size:14px; margin-top:4px; }
  .check input { accent-color:var(--purple); width:18px; height:18px; }
  .actions { display:flex; flex-wrap:wrap; gap:10px; }
  .actions button { font:inherit; cursor:pointer; border:0; }
  .result { position:sticky; top:84px; }
  .big { font-size:clamp(2rem,7vw,2.6rem); font-weight:800; letter-spacing:-.02em; line-height:1.1; margin:2px 0 4px; }
  .save { font-weight:700; color:var(--link); margin:0 0 14px; }
  .rows { margin:0; }
  .rows div { display:flex; justify-content:space-between; gap:12px; padding:9px 0; border-top:1px solid var(--line); font-size:15px; }
  .rows dt { color:var(--muted); }
  .rows dd { margin:0; font-weight:700; text-align:right; white-space:nowrap; }
  .msg { font-size:14px; color:var(--muted); margin:12px 0 0; }
  .msg:empty { display:none; }
  #emi-fields[hidden] { display:none; }
  @media (max-width:760px) { .calc { grid-template-columns:1fr; } .result { position:static; } }
  @media (max-width:380px) { .two { grid-template-columns:1fr; } }
"""
calc_faqs = [
    ("How is the bank offer discount calculated?",
     "The instant discount is the offer percentage of the product price, limited to the maximum cap. If the order is below the offer's minimum transaction value, the discount does not apply. Cashback is subtracted separately because it usually reaches you later."),
    ("Is no-cost EMI really free?",
     "The interest is usually offset by an upfront discount from the seller, but banks may charge GST (18%) on the interest and a processing fee. Enter those amounts here to see the real cost."),
    ("Why doesn't this calculator show current bank offers?",
     "Bank offers on Amazon and other stores change daily and differ by card. Check the offers listed on the product page and enter the one you plan to use."),
]
calc_body = """  <p class="meta">Free to use. Nothing you type leaves your browser.</p>
  <div class="calc">
    <form class="panel" id="calc" novalidate>
      <h2>Enter the offer</h2>
      <div class="callout" style="margin-top:0">We don't list bank offers here because they change every day. <b>Check the offer on the product page and enter it below.</b></div>
      <fieldset>
        <legend>Price and card offer</legend>
        <div class="field">
          <label for="price">Product price</label>
          <div class="input"><span aria-hidden="true">₹</span><input id="price" name="price" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 20000" aria-describedby="price-h"></div>
          <span class="hint" id="price-h">The price shown on the product page before the bank offer.</span>
        </div>
        <div class="two">
          <div class="field">
            <label for="pct">Instant discount</label>
            <div class="input"><input id="pct" name="pct" type="number" inputmode="decimal" min="0" max="100" step="any" placeholder="e.g. 10" aria-describedby="pct-h"><span class="suf" aria-hidden="true">%</span></div>
            <span class="hint" id="pct-h">Percent your card gets.</span>
          </div>
          <div class="field">
            <label for="cap">Max discount (cap)</label>
            <div class="input"><span aria-hidden="true">₹</span><input id="cap" name="cap" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 1500" aria-describedby="cap-h"></div>
            <span class="hint" id="cap-h">"Up to ₹…". Leave blank if none.</span>
          </div>
        </div>
        <div class="two">
          <div class="field">
            <label for="min">Minimum order <small>(optional)</small></label>
            <div class="input"><span aria-hidden="true">₹</span><input id="min" name="min" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 5000" aria-describedby="min-h"></div>
            <span class="hint" id="min-h">Offer applies only above this.</span>
          </div>
          <div class="field">
            <label for="cb">Flat cashback <small>(optional)</small></label>
            <div class="input"><span aria-hidden="true">₹</span><input id="cb" name="cb" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 500" aria-describedby="cb-h"></div>
            <span class="hint" id="cb-h">Usually credited later.</span>
          </div>
        </div>
      </fieldset>
      <fieldset>
        <legend>How you'll pay</legend>
        <div class="radios" role="radiogroup" aria-label="Payment method">
          <label><input type="radio" name="mode" value="full" checked> Full payment</label>
          <label><input type="radio" name="mode" value="nocost"> No-cost EMI</label>
          <label><input type="radio" name="mode" value="emi"> Regular EMI</label>
        </div>
        <div id="emi-fields" hidden>
          <div class="two" style="margin-top:14px">
            <div class="field">
              <label for="interest">Total interest</label>
              <div class="input"><span aria-hidden="true">₹</span><input id="interest" name="interest" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 1200" aria-describedby="int-h"></div>
              <span class="hint" id="int-h">From the EMI plan details.</span>
            </div>
            <div class="field">
              <label for="fee">Processing fee</label>
              <div class="input"><span aria-hidden="true">₹</span><input id="fee" name="fee" type="number" inputmode="decimal" min="0" step="any" placeholder="e.g. 199" aria-describedby="fee-h"></div>
              <span class="hint" id="fee-h">Charged by your bank, if any.</span>
            </div>
          </div>
          <label class="check"><input type="checkbox" id="gst" checked> Add 18% GST on interest and fee</label>
          <span class="hint">With no-cost EMI the seller offsets the interest with a discount, so only the GST and fee count as extra cost.</span>
        </div>
      </fieldset>
      <div class="actions">
        <button type="button" class="btn btn-ghost" id="example">Fill an example</button>
        <button type="reset" class="btn btn-ghost">Clear</button>
      </div>
    </form>

    <section class="panel result" aria-labelledby="res-h">
      <h2 id="res-h">What you'll actually pay</h2>
      <div aria-live="polite" aria-atomic="true">
        <div class="big" id="net">₹0</div>
        <p class="save" id="save">Enter a price to start.</p>
        <dl class="rows">
          <div><dt>Product price</dt><dd id="r-price">₹0</dd></div>
          <div><dt>Instant discount</dt><dd id="r-inst">−₹0</dd></div>
          <div><dt>Cashback (later)</dt><dd id="r-cb">−₹0</dd></div>
          <div><dt>EMI extra cost</dt><dd id="r-emi">+₹0</dd></div>
          <div><dt>Paid at checkout</dt><dd id="r-checkout">₹0</dd></div>
        </dl>
        <p class="msg" id="msg"></p>
      </div>
    </section>
  </div>

  <div class="prose narrow">
    <h2>How the math works</h2>
    <ul>
      <li><b>Instant discount</b> = price × discount %, but never more than the cap. Below the minimum order value it is zero.</li>
      <li><b>Cashback</b> is subtracted from the net price, but it usually arrives later, often as a statement credit or wallet balance. Count it only if you'll actually use it.</li>
      <li><b>No-cost EMI</b> adds the processing fee and GST on the interest and fee. <b>Regular EMI</b> also adds the interest itself.</li>
      <li><b>Net price</b> = price − instant discount − cashback + EMI extra cost.</li>
    </ul>
    <p>Before trusting any discount, check the product's usual price too. Our guide on <a href="/fake-discount-guide.html">spotting fake discounts</a> explains how.</p>
  </div>

  """ + faq_html(calc_faqs)
calc_js = r"""<script>
(function () {
  var f = document.getElementById('calc');
  var inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });
  var rs = function (n) { return '₹' + inr.format(Math.round(n)); };
  var num = function (id) { var v = parseFloat(document.getElementById(id).value); return isFinite(v) && v > 0 ? v : 0; };
  var has = function (id) { return document.getElementById(id).value.trim() !== ''; };
  var set = function (id, t) { document.getElementById(id).textContent = t; };
  var emiBox = document.getElementById('emi-fields');

  function calc() {
    var mode = f.querySelector('input[name="mode"]:checked').value;
    emiBox.hidden = mode === 'full';
    var P = num('price'), pct = Math.min(num('pct'), 100), cap = num('cap'), min = num('min'), cb = num('cb');
    var I = num('interest'), fee = num('fee'), gst = document.getElementById('gst').checked ? 0.18 : 0;
    var notes = [];

    var raw = P * pct / 100, inst = raw;
    if (min && P < min && raw > 0) { inst = 0; notes.push('This price is below the offer’s minimum order of ' + rs(min) + ', so the instant discount won’t apply.'); }
    else if (has('cap') && raw > cap) { inst = cap; notes.push('Cap reached: ' + pct + '% would be ' + rs(raw) + ', but the offer stops at ' + rs(cap) + '.'); }

    var emi = 0;
    if (mode === 'nocost') emi = fee + gst * (I + fee);
    if (mode === 'emi') emi = I + fee + gst * (I + fee);
    if (mode === 'nocost' && emi > 0) notes.push('No-cost EMI still costs you ' + rs(emi) + ' in fees/GST here.');

    var checkout = Math.max(P - inst, 0);
    var net = Math.max(P - inst - cb + emi, 0);
    var saved = P - net;

    set('net', rs(net));
    set('r-price', rs(P));
    set('r-inst', '−' + rs(inst));
    set('r-cb', '−' + rs(cb));
    set('r-emi', '+' + rs(emi));
    set('r-checkout', rs(checkout));
    if (!P) set('save', 'Enter a price to start.');
    else if (saved >= 0) set('save', 'You save ' + rs(saved) + ' (' + (saved / P * 100).toFixed(1) + '% of the price)');
    else set('save', 'This costs ' + rs(-saved) + ' more than paying the price in full.');
    set('msg', notes.join(' '));
  }

  f.addEventListener('input', calc);
  f.addEventListener('change', calc);
  f.addEventListener('submit', function (e) { e.preventDefault(); });
  f.addEventListener('reset', function () { setTimeout(calc, 0); });
  document.getElementById('example').addEventListener('click', function () {
    var ex = { price: 20000, pct: 10, cap: 1500, min: 5000, cb: '', interest: '', fee: '' };
    Object.keys(ex).forEach(function (k) { document.getElementById(k).value = ex[k]; });
    f.querySelector('input[value="full"]').checked = true;
    calc();
  });
  calc();
})();
</script>"""
calc_title = "Bank offer calculator: real price after card discounts"
calc_desc = "Free calculator for Indian shoppers. Enter the price, your card's instant discount %, cap, cashback and EMI costs to see the net price you actually pay."
calc_page = page("bank-offer-calculator.html", calc_title, calc_desc, "Bank offer calculator",
    'Bank offer <span class="grad-text">calculator</span>',
    "Card offers usually come with a cap, a minimum order or EMI strings attached. Enter the offer from the product page and see what you'll really pay.",
    calc_body,
    [{"@context": "https://schema.org", "@type": "WebPage", "name": "Bank offer calculator", "description": calc_desc,
      "url": BASE + "/bank-offer-calculator.html", "inLanguage": "en-IN", "dateModified": UPDATED_ISO},
     crumbs_ld("bank-offer-calculator.html", "Bank offer calculator"), faq_ld(calc_faqs)],
    extra_css=calc_css, script=calc_js)

# ---------------------------------------------------------------- llms.txt
llms = f"""# Going Social Deals

> Hand-picked Amazon India products for home, car and daily life, each rated 3.5 stars or higher by buyers. We do not publish prices: prices change daily and are always shown live on Amazon. New picks are posted first on our Telegram channel, https://t.me/goingsocial.

Going Social Deals is a small, independent affiliate site for Indian shoppers. We shortlist popular products from brands and sellers with a track record, keep only well-rated ones, and link each straight to its Amazon India page so readers can check today's price there. We do not claim to have tested products; descriptions are based on the brands' listings. Links are affiliate links (as an Amazon Associate we earn from qualifying purchases). We also publish plain-English buying guides and free tools that help shoppers judge whether a discount is real.

## Key pages

- [Home]({BASE}/): What the site covers, how products are picked, and the Telegram channel.
- [All picks]({BASE}/picks.html): Every product we currently list, filterable by category.
- [Devotional]({BASE}/devotional.html): Lord Shiva paintings, car dashboard idols and Mahadev keychains.
- [Home decor]({BASE}/home-decor.html): Buddha showpieces, wall clocks, floating shelves and a moon lamp.
- [Electronics]({BASE}/electronics.html): boAt earbuds and neckbands, Noise smartwatches, Ambrane power banks, speakers and accessories.
- [Home & kitchen]({BASE}/home-kitchen.html): Kettles, mixer grinders, storage containers, tiffins and LED bulbs.
- [Grooming]({BASE}/grooming.html): Beard trimmers and hair dryers.
- [Car]({BASE}/car.html): Car dashboard idols of Shiva, Hanuman and Ganesha.

## Guides and tools

- [Shiva paintings for home]({BASE}/guides/shiva-paintings-for-home.html): How to choose a Lord Shiva wall painting by size, frame and placement, with our shortlist and Mahadev gift ideas.
- [Budget earbuds, smartwatches and power banks]({BASE}/guides/budget-earbuds-smartwatches-power-banks.html): Which boAt, Noise and Ambrane product suits which use, and what to check before buying.
- [Kitchen essentials for new homes]({BASE}/guides/kitchen-essentials-for-new-homes.html): A first-month kitchen checklist (kettle, mixer, storage, tiffin, bulbs) from Pigeon, Prestige, CELLO, Milton and Wipro.
- [How to spot fake discounts]({BASE}/fake-discount-guide.html): Eight checks for inflated MRPs, fake sale prices, deal badges, variant pricing and bank-offer math in India.
- [Bank offer calculator]({BASE}/bank-offer-calculator.html): Enter a product price and your card's discount %, cap, cashback and EMI costs to see the real net price.

## Optional

- [Privacy policy]({BASE}/privacy.html): How the site handles data and affiliate links.
"""

# ---------------------------------------------------------------- write
outputs = {
    "llms.txt": llms,
    "bank-offer-calculator.html": calc_page,
    "fake-discount-guide.html": fd_page,
    "guides/shiva-paintings-for-home.html": guide(
        "guides/shiva-paintings-for-home.html",
        "Shiva paintings for home: how to choose size and frame",
        "How to choose a Lord Shiva wall painting for your home or pooja room by size, frame and placement, plus our shortlist of Mahadev canvases, idols and keychains.",
        "Shiva paintings for home",
        'Shiva paintings for your <span class="grad-text">home</span>',
        "Four Lord Shiva canvas paintings we list from Amazon India, how to pick the right size and frame, and two small Mahadev items people often buy with them.",
        shiva_intro, shiva_rows, shiva_choose, shiva_cards, shiva_faqs, shiva_after),
    "guides/budget-earbuds-smartwatches-power-banks.html": guide(
        "guides/budget-earbuds-smartwatches-power-banks.html",
        "Budget earbuds, smartwatches & power banks (boAt, Noise)",
        "Which boAt earbuds or neckband, Noise calling smartwatch and Ambrane 10000mAh power bank suits you, with what to check before buying. Prices live on Amazon India.",
        "Earbuds, smartwatches & power banks",
        'Budget <span class="grad-text">earbuds</span>, smartwatches &amp; power banks',
        "Eight everyday gadgets from boAt, Noise and Ambrane that we list from Amazon India, sorted by what each one is best for.",
        elec_intro, elec_rows, elec_choose, elec_cards, elec_faqs, elec_after),
    "guides/kitchen-essentials-for-new-homes.html": guide(
        "guides/kitchen-essentials-for-new-homes.html",
        "Kitchen essentials for a new home: first-month checklist",
        "Setting up a new kitchen? A short checklist of Pigeon, Prestige, CELLO, Milton and Wipro essentials we list from Amazon India, with what each is best for.",
        "Kitchen essentials for new homes",
        'Kitchen essentials for a <span class="grad-text">new home</span>',
        "Moving into a new flat or setting up a first kitchen? Eight practical basics from brands Indian homes already know, in roughly the order you'll need them.",
        kit_intro, kit_rows, kit_choose, kit_cards, kit_faqs),
}

force = "--force" in sys.argv
for rel, content in outputs.items():
    target = SITE / rel
    if target.exists() and not force:
        sys.exit(f"refusing to overwrite existing {target}")
for rel, content in outputs.items():
    target = SITE / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)
    print("wrote", target)
