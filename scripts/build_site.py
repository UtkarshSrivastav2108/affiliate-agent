#!/usr/bin/env python3
"""Build the deals site (deals-site/) from data/products.json with the shared design system.

Generates (all through scripts/site_layout.py: one header/search/nav/footer, assets/site.css + site.js):
  index.html                 homepage: hero + search, editor's picks, trending rail, categories, collections, more picks
  picks.html, <category>.html, devotional.html, trending.html, campaign pages
                             listing pages with search-within, filters (category/brand/type/store; price only when
                             verified prices exist), sort, URL state, load more; cards keep id=<ASIN> anchors
  p/<ASIN>.html              product detail pages (noindex,follow: catalogue text is still short)
  search.html, saved.html    client-side search results / wishlist (noindex)
  guides.html, about.html, affiliate-disclosure.html, terms.html
  search-index.json          public catalogue fields only (no internal ratings/prices)
  under-299.html             verified prices <= ₹299 only (scripts/under299.py; skipped when none qualify)
Also: product images on hand-written guides (product_images.inject_static), the shared layout on hand-written
pages (site_layout.inject_layout), verified card offers on the calculator (bank_offers.inject), analytics + the
sticky Telegram CTA between markers (inject_snippets), sitemap.xml and robots.txt.

Amazon rules followed: no Amazon prices, ratings or images unless from Amazon's API; every link carries the
Associates tag and rel="sponsored"; we never present ourselves as the seller.
Run:  python3 scripts/build_site.py
"""
import collections
import datetime as dt
import html
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "products.json"
SITE = ROOT / "deals-site"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import site_layout as L  # noqa: E402
import gs_common as gs  # noqa: E402
import guide_data  # noqa: E402
import guide_images  # noqa: E402
import web_stories  # noqa: E402

DEVOTIONAL = ["Shiva Paintings", "Deity Paintings", "Car Dashboard Idols", "Keychains", "Devotional"]
ORDER = DEVOTIONAL + ["Electronics", "Home & Kitchen", "Personal Care", "Car Accessories",
                      "Gifts & Decor", "Fashion", "Beauty"]
ICONS = {
    "Shiva Paintings": "🔱", "Deity Paintings": "🖼️", "Car Dashboard Idols": "🚗",
    "Keychains": "🔑", "Devotional": "📿", "Electronics": "🎧", "Home & Kitchen": "🍳",
    "Personal Care": "🪒", "Car Accessories": "🛞", "Gifts & Decor": "🎁",
    "Fashion": "👜", "Beauty": "💄", "Home Decor": "🪴",
}
STORE_LABEL = {"amazon": "Amazon", "wishlink": "Amazon", "flipkart": "Flipkart", "meesho": "Meesho"}
# Pages that never get the sticky Telegram bar (legal page; Search Console files are skipped separately).
CTA_EXCLUDE = {"privacy.html", "ig.html"}   # ig.html: one job, reel -> product
FOOTER_EXTRA = ""  # kept for compatibility (under-299 link now lives in the homepage collections)
PRICE_SOURCES = {"pa-api", "creators-api", "network-feed", "earnkaro"}
FRESH_HOURS = 48
INDEX_PRODUCT_PAGES = False  # product pages are noindex,follow until each has more than a one-line blurb
# ...except pages with a product note (data/seo/product-notes.json, scripts/product_notes.py): those carry enough
# unique text (about, good for, check before you buy, FAQ) to be indexed and listed in the sitemap.
PRODUCT_NOTES = json.loads((Path(__file__).resolve().parent.parent / "data" / "seo" / "product-notes.json").read_text(encoding="utf-8")) \
    if (Path(__file__).resolve().parent.parent / "data" / "seo" / "product-notes.json").exists() else {}


def product_indexable(p):
    return INDEX_PRODUCT_PAGES or bool(PRODUCT_NOTES.get(p.get("asin")))
e = html.escape

# (file, categories, <title>, h1, short label, intro)
CATEGORY_PAGES = [
    ("devotional.html", DEVOTIONAL, "Shiva paintings, dashboard idols & devotional gifts",
     "Devotional", "Devotional", "Devotional art, idols and pooja essentials for home and car."),
    ("home-decor.html", ["Home Decor", "Gifts & Decor"], "Home decor finds: wall clocks, shelves, Buddha statues",
     "Home decor", "Home decor", "Pieces that change how a room feels."),
    ("home-kitchen.html", ["Home & Kitchen"], "Kitchen essentials: kettles, mixer grinders, storage",
     "Home &amp; kitchen", "Home & kitchen", "Everyday home and kitchen basics from brands Indian homes already use."),
    ("electronics.html", ["Electronics"], "Budget electronics: smart watches, power banks, speakers",
     "Electronics", "Electronics", "Practical gadgets for daily use."),
    ("grooming.html", ["Personal Care", "Beauty"], "Grooming picks: beard trimmers and hair dryers",
     "Grooming &amp; care", "Grooming", "Grooming and personal care from well-known brands."),
    ("car.html", ["Car Accessories", "Car Dashboard Idols"], "For your car: dashboard idols and accessories",
     "For your car", "Car", "Dashboard idols and handy car accessories."),
    ("fashion.html", ["Fashion"], "Fashion accessories: wallets, bags and watches",
     "Fashion", "Fashion", "Clothing and accessories."),
]
PLURAL = {"Keyboard & mouse": "keyboard & mouse sets", "Product": "other finds"}
# What to compare before buying (general buying guidance, never product claims) and our related guides, per page.
CATEGORY_COMPARE = {
    "devotional.html": "Before you buy, compare the size with your wall or dashboard space, framed versus unframed canvas, and the material (resin, brass or metal). Exact dimensions are on the store page.",
    "home-decor.html": "Before you buy, compare the dimensions with your space, the material and finish, and whether wall pieces need drilling. Exact sizes are on the store page.",
    "home-kitchen.html": "Before you buy, compare capacity, wattage, the material that touches food (steel, glass or plastic) and the warranty on the store page.",
    "electronics.html": "Before you buy, compare battery life, the charging port, warranty and the return policy on the store page.",
    "grooming.html": "Before you buy, compare corded versus cordless use, battery runtime, the attachments included and the warranty.",
    "car.html": "Before you buy, check how it fixes to the dashboard (adhesive or magnetic base), its size and the material.",
    "fashion.html": "Before you buy, compare the material, the size chart and the return policy on the store page.",
}
CATEGORY_GUIDES = {
    "devotional.html": [("/guides/shiva-paintings-for-home.html", "Shiva paintings for home: size and framing guide")],
    "home-decor.html": [("/guides/shiva-paintings-for-home.html", "Shiva paintings for home: size and framing guide")],
    "home-kitchen.html": [("/guides/kitchen-essentials-for-new-homes.html", "Kitchen essentials for a new home")],
    "electronics.html": [("/guides/budget-earbuds-smartwatches-power-banks.html", "Budget earbuds, smartwatches and power banks")],
}
ALWAYS_GUIDES = [("/fake-discount-guide.html", "How to spot a fake discount")]
CAR_GUIDE = ("/guides/car-dashboard-idols.html", "How to stick an idol on a car dashboard")
CATEGORY_GUIDES["car.html"] = [CAR_GUIDE]
CATEGORY_GUIDES["devotional.html"] = CATEGORY_GUIDES["devotional.html"] + [CAR_GUIDE]
for _g in guide_data.GUIDES:  # catalogue guides link from their category page (only shown once the page exists)
    for _page in _g.get("link_from", []):
        CATEGORY_GUIDES[_page] = CATEGORY_GUIDES.get(_page, []) + [(f"/guides/{_g['slug']}.html", _g["link_label"])]
# Category <title>s phrased the way people search (Google autocomplete clusters in data/seo/keyword-map.json).
# Each stays <= 39 chars so "<title> | Going Social Deals" fits in 60. A category page only uses it while it exists.
CATEGORY_SEO_TITLE = {
    "devotional.html": "Shiva Paintings, Idols & Pooja Items",
    "home-decor.html": "Home Decor Items for Living Room",
    "home-kitchen.html": "Mixer Grinders, Kettles & Kitchen Items",
    "electronics.html": "Smartwatches & Power Banks on Budget",
    "grooming.html": "Hair Dryers & Beard Trimmers",
    "car.html": "Car Dashboard Idols: Ganesh & Hanuman",
    "fashion.html": "Winter Shawls & Stoles for Women",
}
HOME_TITLE = "Going Social Deals: Home Decor & Devotional Finds"
# Category meta descriptions (what the search snippet says), same source as the titles.
CATEGORY_SEO_DESC = {
    "devotional.html": "Lord Shiva paintings, car dashboard idols, Mahadev keychains and pooja items from Amazon India, with tips on size, placement and care.",
    "home-decor.html": "Home decor items for the living room: wall clocks, moon lamps, fairy lights, Buddha statues, vases and photo frames, with size and placement tips.",
    "home-kitchen.html": "Mixer grinders, electric kettles, storage containers, tiffins and LED bulbs for Indian kitchens, with plain buying tips before you order.",
    "electronics.html": "Budget smartwatches with calling, 10000mAh power banks, fast-charging cables and keyboard-mouse combos, with what to check before buying.",
    "grooming.html": "Hair dryers, beard trimmers and makeup kits from Havells, Philips, Nova and more, with tips on wattage, settings and safe use.",
    "car.html": "Car dashboard idols of Ganesh, Hanuman and Shiva: pick the size and material, and fix one safely away from the airbag. From Amazon India.",
    "fashion.html": "Warm woollen shawls and pashmina-style stoles for women for winter, from Amazon India. Check size, fabric and care on the store page.",
}
# Hindi landing pages for our strongest categories (commercial Hindi searches: "ghar sajane ka saman",
# "shiv ji ki murti", "car me hanuman ji ki murti" ... from data/seo/keyword-map.json). Same products as the English
# category, Hindi intro + FAQ. FAQ answers: general advice; customs are described as traditions.
HINDI_CATEGORY_PAGES = [
    {"file": "shiv-ji-ki-painting-aur-murti.html", "en": "devotional.html",
     "cats": ["Shiva Paintings", "Deity Paintings", "Devotional", "Keychains"],
     "title": "शिव जी की पेंटिंग, मूर्ति और पूजा सामान", "crumb": "शिव जी की पेंटिंग और पूजा सामान",
     "h1": "शिव जी की पेंटिंग, मूर्ति और पूजा का सामान",
     "desc": "घर के लिए शिव जी की पेंटिंग, महादेव की मूर्ति, रुद्राक्ष माला, अगरबत्ती और महादेव कीचेन। साइज़, दिशा और देखभाल की आसान जानकारी के साथ।",
     "lede": "महादेव की पेंटिंग, पूजा का सामान और भक्ति से जुड़े छोटे गिफ्ट, एक जगह। हर उत्पाद हमने store पर देखकर सूची में रखा है; आज की कीमत store पेज पर दिखती है।",
     "faq": [("घर में शिव जी की पेंटिंग किस दिशा में लगानी चाहिए?", "वास्तु की ज़्यादातर किताबें उत्तर या उत्तर-पूर्व की दीवार बताती हैं। यह परंपरा है, नियम नहीं; अपने परिवार की मान्यता के अनुसार लगाएं।"),
             ("पेंटिंग का साइज़ कैसे चुनें?", "सोफे या बेड के ऊपर पेंटिंग उसकी चौड़ाई की लगभग दो-तिहाई हो तो अच्छी लगती है। खरीदने से पहले दीवार नाप लें और store पेज पर साइज़ देखें।"),
             ("फ्रेम वाली पेंटिंग लें या बिना फ्रेम की?", "फ्रेम वाली पेंटिंग सीधे टांग सकते हैं। बिना फ्रेम का कैनवास हल्का होता है, पर उसे टांगने के लिए फ्रेम या हुक अलग से चाहिए।"),
             ("कैनवास पेंटिंग की सफाई कैसे करें?", "सूखे, मुलायम कपड़े से हल्के हाथ से धूल हटाएं। पानी या केमिकल न लगाएं और सीधी धूप से बचाएं।")]},
    {"file": "car-dashboard-murti.html", "en": "car.html",
     "cats": ["Car Dashboard Idols", "Car Accessories"],
     "title": "कार डैशबोर्ड मूर्ति: गणेश, हनुमान, शिव", "crumb": "कार डैशबोर्ड मूर्ति",
     "h1": "कार डैशबोर्ड के लिए भगवान की मूर्ति",
     "desc": "कार डैशबोर्ड के लिए गणेश जी, हनुमान जी और महादेव की मूर्तियाँ। सही साइज़, मटेरियल और एयरबैग से दूर सुरक्षित तरीके से लगाने की जानकारी।",
     "lede": "नई गाड़ी में सबसे पहले भगवान की छोटी मूर्ति लगाई जाती है। यहाँ गणेश जी, हनुमान जी और शिव जी की डैशबोर्ड मूर्तियाँ हैं; साइज़ और मटेरियल store पेज पर देखें।",
     "faq": [("कार में भगवान की मूर्ति कहाँ रखें?", "डैशबोर्ड के बीच में या बगल वाली सीट की तरफ़, नीचे की ओर, जहाँ से सड़क का नज़ारा न रुके। एयरबैग के ढक्कन (SRS या AIRBAG लिखा) पर कभी न लगाएं।"),
             ("मूर्ति को डैशबोर्ड पर कैसे चिपकाएं?", "जगह को सूखे कपड़े से साफ करें, टेप लगाकर लगभग 30 सेकंड दबाएं और गाड़ी चलाने से पहले कुछ घंटे जमने दें।"),
             ("कार में कौन से भगवान की मूर्ति रखें?", "ज़्यादातर लोग गणेश जी या हनुमान जी रखते हैं, शिव भक्त महादेव। जिस रूप की आपका परिवार पूजा करता है, वही चुनें।"),
             ("एक्रेलिक या धातु की मूर्ति, कौन सी बेहतर?", "एक्रेलिक हल्की होती है और टेप पर कम ज़ोर पड़ता है। धातु या सोने-चाँदी की परत वाली मूर्ति भारी होती है, उसे मज़बूत टेप चाहिए।")]},
    {"file": "ghar-sajane-ka-saman.html", "en": "home-decor.html",
     "cats": ["Home Decor", "Gifts & Decor"],
     "title": "घर सजाने का सामान: लिविंग रूम डेकोर", "crumb": "घर सजाने का सामान",
     "h1": "घर सजाने का सामान: दीवार घड़ी, लाइट, मूर्ति और गिफ्ट",
     "desc": "घर सजाने का सामान: दीवार घड़ी, मून लैंप, फेयरी लाइट, बुद्ध की मूर्ति, फूलदान, फोटो फ्रेम और गिफ्ट। साइज़ और जगह चुनने की आसान जानकारी।",
     "lede": "लिविंग रूम, बेडरूम और बालकनी को सुंदर बनाने वाले उत्पाद: दीवार घड़ी, लाइट, बुद्ध की मूर्ति, फूलदान, फोटो फ्रेम और गिफ्ट। आज की कीमत store पेज पर देखें।",
     "faq": [("लिविंग रूम के लिए कितनी बड़ी दीवार घड़ी लें?", "आम दीवार के लिए 40-60 सेमी व्यास की घड़ी अच्छी लगती है। बड़ी खाली दीवार हो तो इससे बड़ी, छोटी दीवार हो तो 25-35 सेमी।"),
             ("बुद्ध की मूर्ति घर में कहाँ रखें?", "लिविंग रूम, प्रवेश या ध्यान के कोने में, साफ़ और ऊँची जगह पर। वास्तु की किताबें पूर्व या उत्तर-पूर्व बताती हैं; यह परंपरा है, नियम नहीं।"),
             ("फेयरी लाइट रात भर जला सकते हैं?", "LED लाइट कम गरम होती हैं, फिर भी सोते या बाहर जाते समय बंद करना अच्छा है। कटी हुई तार वाली लाइट इस्तेमाल न करें।"),
             ("गृह प्रवेश पर कौन सा सजावटी गिफ्ट दें?", "मोमबत्ती, दीया या टी-लाइट होल्डर, फूलदान या फोटो फ्रेम जैसे सामान जो हर घर में काम आते हैं। बड़ी मूर्ति तभी दें जब घर में जगह का पता हो।")]},
]

# Questions shoppers ask before buying in each category. General, verifiable buying guidance only: no product claims,
# prices, ratings or medical/legal advice. Rendered visibly on the category page + FAQPage JSON-LD (same text).
CATEGORY_FAQ = {
    "devotional.html": [
        ("How do I pick the right size of painting for my wall?",
         "A painting usually looks balanced when it covers about half to two-thirds of the width of the furniture below it. Measure the wall first and compare it with the dimensions on the store page."),
        ("Resin, brass or metal idol: what is the difference?",
         "Resin (polyresin) idols are light and show fine detail but can chip if dropped. Brass and other metal idols are heavier and last longer; brass slowly darkens unless it is cleaned. The material is listed on the store page."),
        ("Are these good as gifts?",
         "Paintings, idols and spiritual keychains are common griha pravesh, Diwali and return gifts. If you need it by a certain day, check the delivery date on the store page before ordering."),
    ],
    "home-decor.html": [
        ("Will I need to drill the wall?",
         "Heavier frames, shelves and clocks usually need a screw or wall plug. Light pieces can often hang on adhesive hooks; check the weight on the store page against the hook's rated load."),
        ("How do I choose a size that suits the room?",
         "Measure the space and mark it with paper or tape before buying. Pieces that look large in photos are often smaller in a real room, so go by the dimensions, not the picture."),
        ("What if it arrives damaged?",
         "The store handles returns and replacements. Photograph the box and the item when you open it, and check the return window on the order page."),
    ],
    "home-kitchen.html": [
        ("How much wattage does a mixer grinder need?",
         "Higher wattage helps with hard jobs such as dry masalas and idli batter. For light daily chutneys a lower-wattage model is enough. Also compare the number of jars and the warranty on the store page."),
        ("Steel, glass or plastic: which is better for food?",
         "Stainless steel and glass do not hold smells or stains and suit hot food. Food-grade plastic is lighter and cheaper. Check that anything touching hot food says it is heat-safe."),
        ("Do I need to register the warranty?",
         "Some brands ask you to register the product or keep the invoice. Download the invoice from your order page and keep it with the warranty card."),
    ],
    "electronics.html": [
        ("Why does a power bank charge my phone fewer times than its mAh suggests?",
         "The rated mAh is the battery cell capacity. Some energy is lost converting it to your phone's charging voltage, so real-world output is lower than the number on the box."),
        ("What does an IP rating on a smartwatch or earbuds mean?",
         "An IP rating describes protection against dust and water. IP67 or IP68 generally means splash and short immersion resistance, not swimming or showering, unless the brand says so."),
        ("What should I check before buying a budget gadget?",
         "Check the charging port (USB-C is now common), the warranty period and how claims are handled, and the return policy on the store page."),
    ],
    "grooming.html": [
        ("Corded or cordless trimmer?",
         "Cordless trimmers are easier to handle and travel with; corded ones never run out mid-trim. Many trimmers work both ways. Compare the stated runtime and charging time."),
        ("What wattage hair dryer is right for home use?",
         "Around 1000 to 1200 W is common for home use and is enough for most hair. Look for more than one heat setting and a cool setting, which is gentler on hair."),
        ("Any safety tips?",
         "Keep hair dryers and corded trimmers away from water, unplug them after use and let them cool before storing. Follow the cleaning instructions in the manual."),
    ],
    "car.html": [
        ("Where should I place a dashboard idol?",
         "Keep it low on the dashboard where it does not block your view of the road, and never on or near the airbag cover, because an airbag can throw objects when it opens."),
        ("Will the adhesive hold in summer?",
         "Strong heat in a parked car can soften adhesive tape. Clean the spot first, press the base firmly and let it set before driving, and check it now and then in summer."),
        ("Acrylic or metal idol for the car?",
         "Acrylic is light, so it puts less load on the adhesive. Metal and plated idols look richer but are heavier; check the weight and base size on the store page."),
    ],
    "fashion.html": [
        ("Is a pashmina-style stole real pashmina?",
         "Genuine Pashmina comes from Kashmir and carries a GI tag. Many affordable stoles are pashmina-style blends of wool, viscose or acrylic. The material is listed on the store page."),
        ("How should I wash a woollen shawl?",
         "Follow the care label. Most woollen shawls need a gentle hand wash in cold water or dry cleaning, and should dry flat in the shade."),
        ("How do I get the right size?",
         "Check the size chart on the store page, and the return or exchange policy in case it does not fit."),
    ],
}


def faq_block(faqs, heading="Before you buy: common questions"):
    """(visible HTML, FAQPage JSON-LD) with identical text, or ("", None)."""
    if not faqs:
        return "", None
    items = "".join(f'<details class="gs-faq__item"><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faqs)
    vis = f'<section class="gs-faq" aria-labelledby="faq-h"><h2 id="faq-h" class="gs-display">{e(heading)}</h2>{items}</section>'
    ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs]}
    return vis, ld


def category_faq(fname):
    return faq_block(CATEGORY_FAQ.get(fname))


def category_extra(fname):
    """Buying guidance + links to our guides for a category page header ("" when there is nothing specific)."""
    tip = CATEGORY_COMPARE.get(fname, "")
    hi_page = next((h["file"] for h in HINDI_CATEGORY_PAGES if h["en"] == fname), None)
    links = [(h, l) for h, l in CATEGORY_GUIDES.get(fname, []) + ALWAYS_GUIDES if (SITE / h.lstrip("/")).exists()]
    out = f'<p class="gs-pagehead__tip">{e(tip)}</p>' if tip else ""
    if links:
        out += ('<p class="gs-pagehead__guides">Read first: '
                + " · ".join(f'<a href="{e(h)}">{e(l)}</a>' for h, l in links) + "</p>")
    if hi_page:
        out += f'<p class="gs-pagehead__guides"><a href="/{hi_page}" hreflang="hi" lang="hi">यह श्रेणी हिंदी में देखें →</a></p>'
    return out


def env(key, default=""):
    """Read a value from the project .env without printing anything."""
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip()
    return os.environ.get(key, default)


def affiliate_url(p, tag):
    store = p.get("store", "amazon")
    if store == "amazon":
        return f"https://www.amazon.in/dp/{p['asin']}?tag={quote(tag)}"
    return p["url"]  # Flipkart/Meesho: url must already be an affiliate link


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def pkey(p):
    return p.get("asin") or slug(p["title"])[:40]


def ppath(k):
    """Site path of a product detail page. Lowercase: Netlify 301s capitalised paths (see gs_common.product_page_name)."""
    return f"/p/{str(k).lower()}.html"


IMAGES = {}  # product key -> resolved image entry (scripts/product_images.py), filled in main()
RANK = {}    # product key -> recommended position (trend + buyer signals; see about.html)
ADDED = {}   # product key -> ISO date first verified (data/catalog.json)
DROPS = {}   # price drops from PA-API prices (price_drop_watcher.py)
EDITORIAL = {}  # ASIN -> {"best_for", "why", "guide", "guide_title"} from our own guide tables
PAGE_TITLES = {}  # product key -> unique short name for its detail page <title>


def unique_short_titles(products, n=38):  # 38 + "…" + " | Going Social Deals" <= 60
    """Short names for <title>; when two products cut to the same text, keep their distinguishing last word (e.g. CR-273)."""
    out, seen = {}, {}
    for p in products:
        seen.setdefault(short_title(p["title"], n), []).append(p)
    for s, ps in seen.items():
        for p in ps:
            tail = p["title"].split()[-1]
            out[pkey(p)] = s if len(ps) == 1 else f"{short_title(p['title'], n - len(tail) - 1).rstrip('…')} {tail}"
    return out


def image_for(p):
    """Resolved image for a product card, or None (then the card is not rendered)."""
    import product_images as pi
    return IMAGES.get(pi.key(p)) or pi.resolve(p, write=False)[0]


def store_label(p):
    s = p.get("store", "amazon")
    return p.get("store_name") or STORE_LABEL.get(s) or s.title()


BUY_AMAZON, BUY_OTHER, BUY_DEAL = "Amazon पर देखें", "उत्पाद देखें", "डील देखें"
BUY_WISHLINK = "Wishlink पर देखें"


def buy_label(p):
    """Owner rule (29 Nov 2026): Hindi buttons. Amazon products -> "Amazon पर देखें", other stores -> "उत्पाद देखें".
    The button names the page it really opens: a Wishlink share link says Wishlink, even if Amazon sells the product."""
    if p.get("store") == "wishlink":
        return BUY_WISHLINK
    return BUY_AMAZON if store_label(p) == "Amazon" else BUY_OTHER


_BRANDS = None


def brand_of(p):
    """Brand only when the title starts with a known brand (data/brands.json); never guessed."""
    global _BRANDS
    if _BRANDS is None:
        f = ROOT / "data" / "brands.json"
        cfg = json.loads(f.read_text()) if f.exists() else {}
        _BRANDS = (cfg.get("overrides", {}), sorted(cfg.get("known", []), key=len, reverse=True))
    over, known = _BRANDS
    if pkey(p) in over:
        return over[pkey(p)] or ""
    if p.get("brand"):
        return p["brand"]
    t = (p.get("title") or "").lower()
    for b in known:
        if t.startswith(b.lower() + " ") or t == b.lower():
            return b
    return ""


def type_label(p):
    import product_images as pi
    return pi.LABELS[pi.product_type(p)]


def plural(label):
    if label in PLURAL:
        return PLURAL[label]
    low = label[0].lower() + label[1:] if not label[:2].isupper() else label
    if low.endswith("s"):
        return low
    return low + ("es" if low.endswith(("ch", "sh", "x")) else "s")


def verified_price(p, now=None):
    """(price, source, verified_at) only for an authorized, fresh price; Amazon only via Amazon's API."""
    src, price, when = p.get("price_source"), p.get("price_inr"), p.get("price_verified_at")
    if src not in PRICE_SOURCES or not isinstance(price, (int, float)) or not when:
        return None
    if p.get("store", "amazon") in ("amazon", "wishlink") and src not in ("pa-api", "creators-api"):
        return None
    try:
        t = dt.datetime.fromisoformat(str(when).replace("Z", "+00:00"))
    except ValueError:
        return None
    now = now or dt.datetime.now(t.tzinfo)
    if (now - t).total_seconds() > FRESH_HOURS * 3600:
        return None
    return price, src, t


def short_title(s, n):
    """Product name cut at a word boundary (no trailing separators)."""
    if len(s) <= n:
        return s
    return s[:n].rsplit(" ", 1)[0].rstrip(" ,-–|&(") + "…"


def clip(s, n):
    return s if len(s) <= n else s[:n - 1].rsplit(" ", 1)[0].rstrip(" ,;:-") + "…"


def badge(p):
    d = DROPS.get(p.get("asin")) if p.get("asin") in DROPS and p.get("price_source") == "pa-api" else None
    return f'<span class="pcard__badge">🔥 Price Drop · {d["pct"]}% lower</span>' if d else ""


def card(p, tag, placement=""):
    """Product card (shared everywhere). Empty string when the product has no valid image."""
    img = image_for(p)
    if not img:
        return ""  # never a card without an image; listed in reports/missing-images.md
    import product_images as pi
    k, brand, typ = pkey(p), brand_of(p), type_label(p)
    vp = verified_price(p)
    meta = (f"<b>{e(brand)}</b><span aria-hidden=\"true\">·</span>" if brand else "") + f"<span>{e(typ)}</span>"
    price_attr = f' data-price="{vp[0]}" data-price-source="{e(vp[1])}"' if vp else ""
    price = (f'<p class="pcard__price">₹{vp[0]:,}<small>verified {vp[2]:%-d %b, %H:%M}</small></p>' if vp else "")
    return f"""
      <article class="pcard" id="{e(k)}" data-key="{e(k)}" data-title="{e(p['title'])}" data-brand="{e(brand)}" data-category="{e(p['category'])}" data-type="{e(typ)}" data-store="{e(store_label(p))}" data-rank="{RANK.get(k, 999)}" data-added="{ADDED.get(k, '')}"{price_attr}{f' data-placement="{e(placement)}"' if placement else ''}>
        <div class="pcard__media">{pi.media_html(img, p['title'], note=pi.store_note(store_label(p)))}</div>{badge(p)}
        <button class="pcard__save" type="button" data-save="{e(k)}" aria-pressed="false" aria-label="Save {e(p['title'])}">{L.I['heart']}</button>
        <div class="pcard__body">
          <div class="pcard__meta">{meta}</div>
          <h3 class="pcard__title"><a href="{ppath(k)}">{e(p['title'])}</a></h3>
          <p class="pcard__blurb">{e(p.get('blurb', ''))}</p>{price}
          <div class="pcard__foot"><a class="gs-btn gs-btn--primary pcard__buy" href="{e(affiliate_url(p, tag))}" target="_blank" rel="sponsored nofollow noopener"><span lang="hi">{e(buy_label(p))}</span></a>
            <p class="pcard__fine">Sold by the store · affiliate link</p></div>
        </div>
      </article>"""


# ------------------------------------------------------------------ listing (filters + sort + search-within)

def facet(group, legend, values, labels=None, visible=8):
    def opt(v, n):
        lbl = (labels or {}).get(v, v)
        return (f'<label class="fopt"><input type="checkbox" data-f="{group}" value="{e(v)}" data-label="{e(lbl)}">'
                f'<span>{e(lbl)}</span><em>{n}</em></label>')
    head = "".join(opt(v, n) for v, n in values[:visible])
    rest = values[visible:]
    more = (f'<div class="fmore" id="fmore-{group}" hidden>{"".join(opt(v, n) for v, n in rest)}</div>'
            f'<button class="fmore-btn" type="button" data-fmore aria-expanded="false" aria-controls="fmore-{group}">Show all {len(values)}</button>') if rest else ""
    return f'<fieldset class="fgroup"><legend>{e(legend)}</legend>{head}{more}</fieldset>'


def listing(items, tag, placement="listing", search_placeholder="Search within these products"):
    shown = [p for p in items if image_for(p)]
    cards = "".join(card(p, tag, placement) for p in sorted(shown, key=lambda p: RANK.get(pkey(p), 999)))
    groups = []
    cats = collections.Counter(p["category"] for p in shown)
    brands = collections.Counter(brand_of(p) for p in shown if brand_of(p))
    types = collections.Counter(type_label(p) for p in shown)
    stores = collections.Counter(store_label(p) for p in shown)
    if len(cats) > 1:
        groups.append(facet("category", "Category", sorted(cats.items(), key=lambda x: (-x[1], x[0]))))
    if len(types) > 1:
        groups.append(facet("type", "Product type", sorted(types.items(), key=lambda x: (-x[1], x[0]))))
    if len(brands) > 1:
        groups.append(facet("brand", "Brand", sorted(brands.items(), key=lambda x: x[0].lower())))
    if len(stores) > 1:
        groups.append(facet("store", "Store", sorted(stores.items())))
    priced = [p for p in shown if verified_price(p)]
    if len(priced) >= 3:  # price filter only with verified prices
        groups.append('<fieldset class="fgroup"><legend>Price (₹, verified)</legend><div class="frange">'
                      '<label><span class="vh">Minimum price</span><input type="number" inputmode="numeric" min="0" placeholder="Min" data-min></label>'
                      '<label><span class="vh">Maximum price</span><input type="number" inputmode="numeric" min="0" placeholder="Max" data-max></label></div></fieldset>')
    sorts = [("rec", "Recommended"), ("name", "Name A–Z")]
    if len({ADDED.get(pkey(p)) for p in shown if ADDED.get(pkey(p))}) > 1:
        sorts.insert(1, ("new", "Newest"))
    if len(priced) >= 3:
        sorts += [("price-asc", "Price: low to high"), ("price-desc", "Price: high to low")]
    has_filters = bool(groups)
    filters = (f"""<aside class="filters" aria-label="Filters" tabindex="-1">
        <div class="filters__head"><h2>Filters</h2><button class="gs-icon-btn" type="button" data-filters-close aria-label="Close filters">{L.I['x']}</button></div>
        <div class="filters__body">{''.join(groups)}</div>
        <div class="filters__foot"><button class="gs-btn gs-btn--outline" type="button" data-filters-reset>Reset</button><button class="gs-btn gs-btn--dark" type="button" data-filters-apply>Show results</button></div>
      </aside>""" if has_filters else "")
    sort_opts = "".join(f'<option value="{v}">{l}</option>' for v, l in sorts)
    return f"""<div class="listing{'' if has_filters else ' listing--nofilters'}" data-listing>
      {filters}
      <div>
        <div class="toolbar">
          <p class="toolbar__count" data-count aria-live="polite"><b>{len(shown)}</b> products</p>
          <div class="toolbar__search">{L.search_form("listing", search_placeholder, prefill=False, label="Search within this page")}</div>
          {'<button class="gs-btn gs-btn--outline toolbar__filters" type="button" data-filters-open aria-expanded="false">' + L.I['filter'] + 'Filters</button>' if has_filters else ''}
          <label class="gs-select"><span class="vh">Sort by</span><select data-sort aria-label="Sort products">{sort_opts}</select></label>
        </div>
        <div class="chips-active" data-chips hidden></div>
        <h2 class="vh">Products</h2>
        <div class="pgrid">{cards}
        </div>
        <div class="empty" data-empty hidden>{L.I['empty']}<h2>No products match</h2><p>Try removing a filter or searching for a shorter word.</p>
          <button class="gs-btn gs-btn--dark" type="button" data-clear-all>Clear all filters</button></div>
        <div class="loadmore" data-more hidden><button class="gs-btn gs-btn--outline" type="button">Show more</button></div>
      </div>
    </div>"""


def related_cats(current):
    links = [f'<a class="gs-quick-a" href="/{f}">{e(lbl)}</a>' for f, cats, _, _, lbl, _ in CATEGORY_PAGES
             if f != current and (SITE / f).exists()]
    return ('<section class="gs-section"><div class="gs-container"><div class="gs-section__head"><div><h2>Related categories</h2></div></div>'
            f'<div class="gs-quick">{"".join(links)}<a href="/picks.html">All picks</a></div></div></section>') if links else ""


FORMLESS_MAP = ROOT / "data" / "formless-wishlink-map.json"
FORMLESS_PAGES = ("devotional.html", "shiv-ji-ki-painting-aur-murti.html")   # + /ig.html (the Formless bio pages)


WISHLINK_LINKS = ROOT / "data" / "wishlink-links.json"


def wishlink_post_for(asin):
    """The owner's Wishlink post (an Instagram reel with tagged products) that includes this product, or None."""
    try:
        posts = json.loads(WISHLINK_LINKS.read_text(encoding="utf-8")).get("posts", [])
    except (OSError, ValueError):
        return None
    a = str(asin or "").upper()
    hits = [x for x in posts if a and a in [str(y).upper() for y in x.get("asins", [])]
            and re.match(r"^https://(www\.)?wishlink\.com/", str(x.get("url", "")))]
    return hits[-1] if hits else None   # newest post first (ids grow)


def formless_rows(products, limit=4):
    """(product, Wishlink URL, Hindi label) of the newest mapped reels, newest first."""
    try:
        items = json.loads(FORMLESS_MAP.read_text(encoding="utf-8")).get("items", [])
    except (OSError, ValueError):
        return []
    by_asin = {str(p.get("asin", "")).upper(): p for p in products if p.get("asin")}
    rows, seen = [], set()
    for it in sorted(items, key=lambda x: x.get("added", ""), reverse=True):
        p = by_asin.get(str(it.get("asin", "")).upper())
        wl = str(it.get("wishlink", ""))
        if not p or p["asin"] in seen or not re.match(r"^https://(www\.)?wishlink\.com/", wl):
            continue
        seen.add(p["asin"])
        rows.append((p, wl, it.get("label_hi") or p["title"]))
        if len(rows) >= limit:
            break
    return rows


def formless_featured(products, tag, limit=4):
    """'आज की कथा से जुड़ी चीज़': products mapped to the newest Formless Realm reels (data/formless-wishlink-map.json),
    newest first, shown at the top of the Instagram bio pages. Real catalogue products only; each card keeps our
    tagged store link and adds the owner's Wishlink link. No prices; '#ad · affiliate link' stays visible."""
    rows = formless_rows(products, limit)
    if not rows:
        return ""
    cards = "".join(card(p, tag, placement="formless-today") for p, _, _ in rows)
    wls = "".join(f'<li style="margin:8px 0"><a class="gs-btn" href="{e(wl)}" target="_blank" rel="sponsored nofollow noopener" data-key="{e(pkey(p))}" data-placement="formless-today">'
                  f'Wishlink पर देखें: {e(label)}</a></li>' for p, wl, label in rows)
    return (f'<section class="gs-section ff-today" aria-labelledby="h-ff-today" lang="hi">'
            f'<h2 id="h-ff-today">आज की कथा से जुड़ी चीज़</h2>'
            f'<p class="gs-fine">Formless Realm की reels में दिखी चीज़ें। फोटो और आज की कीमत store पेज पर। #ad · affiliate link</p>'
            f'<div class="pgrid">{cards}</div><ul class="ff-wl" style="list-style:none;padding:0">{wls}</ul></section>')


def listing_page(items, tag, *, path, title, desc, h1, lede, crumb, nav, active=None, robots=None, kicker="Shop",
                 placement="listing", related=True, extra="", faq_html="", faq_ld=None, body_attrs="", lang="en-IN",
                 home="Home", note=None, top=""):
    items = [p for p in items if image_for(p)]
    crumbs = [(home, "/"), (crumb, None)]
    body = f"""<div class="gs-container">
  {L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">{e(kicker)}</p><h1 class="gs-display">{h1}</h1><p>{e(lede)}</p>{extra}</div>
  {top}
  {listing(items, tag, placement)}
  <p class="gs-note">{note or "Prices and availability are shown on the store page and change often. Tap “Amazon पर देखें” / “उत्पाद देखें” to see today’s price. We are not the seller."}</p>
  {faq_html}
</div>
{related_cats(path.lstrip('/')) if related else ''}"""
    lds = [L.crumbs_ld(crumbs, path),
           {"@context": "https://schema.org", "@type": "CollectionPage", "name": re.sub("<[^>]+>", "", h1).replace("&amp;", "&"),
            "description": desc, "url": L.SITE_URL + path, "inLanguage": "en-IN"}]
    if not robots and items:  # the visible product list, in page order (names + our detail pages; no offers/ratings)
        lds.append({"@context": "https://schema.org", "@type": "ItemList", "name": re.sub("<[^>]+>", "", h1).replace("&amp;", "&"),
                    "numberOfItems": len(items),
                    "itemListElement": [{"@type": "ListItem", "position": i, "url": L.SITE_URL + ppath(pkey(p)), "name": p["title"]}
                                        for i, p in enumerate(items, 1)]})
    if faq_ld:
        lds.append(faq_ld)
    return L.page(title=title, desc=desc, path=path, body=body, nav=nav, active=active or path, robots=robots, lds=lds,
                  body_attrs=body_attrs, lang=lang)


def render(products, tag, title, desc, h1, lede):
    """Backward-compatible wrapper (older callers): a listing page at /picks.html-style URL."""
    return listing_page(products, tag, path="/picks.html", title=title, desc=desc, h1=h1, lede=lede, crumb="All picks",
                        nav=NAV or build_nav([p for p in products if image_for(p)]))


# ------------------------------------------------------------------ homepage

CAR_GUIDES = ("car-dashboard-idols", "car-dashboard-par-bhagwan-ki-murti")  # best search impressions, linked high on the homepage


def season_guides(today=None, lead=50):
    """Slugs of guides whose festival is 1-`lead` days away, nearest first, then the car guides."""
    import guide_writer
    today = today or dt.date.today()
    data = gs.load_json(guide_writer.KEYWORDS, {})
    rows = data.get("clusters", data) if isinstance(data, dict) else data
    by_id = {c.get("id") or c.get("cluster"): c for c in rows} if isinstance(rows, list) else rows
    near = []
    for g in guide_data.GUIDES:
        cluster = by_id.get(g.get("cluster"))
        days = guide_writer.festival_days(cluster, today) if isinstance(cluster, dict) else None
        if days is not None and 2 <= days <= lead:
            near.append((days, g["slug"]))
    return [slug for _, slug in sorted(near, key=lambda x: x[0])][:4] + list(CAR_GUIDES)


def home_page(products, featured, trending, more, collections_, tag, nav, cat_tiles):
    import product_images as pi
    lead, side = (featured[0], featured[1:5]) if featured else (None, [])
    lead_html = ""
    if lead:
        img = image_for(lead)
        ed = EDITORIAL.get(lead.get("asin"), {})
        lead_cls = " feature__lead--noimg" if img.get("kind") == "tile" else ""
        lead_html = f"""<article class="feature__lead{lead_cls}" data-key="{e(pkey(lead))}" data-placement="home-feature">
          <a href="{ppath(pkey(lead))}" tabindex="-1" aria-hidden="true">{pi.media_html(img, lead['title'], eager=True, note=pi.store_note(store_label(lead)))}</a>{badge(lead)}
          <div class="feature__body">
            <p class="gs-kicker">Editor’s pick · {e(type_label(lead))}</p>
            <h3><a href="{ppath(pkey(lead))}">{e(lead['title'])}</a></h3>
            <p>{e(lead.get('blurb', ''))}{(' ' + e(ed['best_for']) + '.') if ed.get('best_for') else ''}</p>
            <div class="pd__row"><a class="gs-btn gs-btn--primary" href="{e(affiliate_url(lead, tag))}" target="_blank" rel="sponsored nofollow noopener" lang="hi">{e(buy_label(lead))}</a>
              <a class="gs-btn gs-btn--outline" href="{ppath(pkey(lead))}">Details</a></div>
            <p class="pd__fine">Sold by the merchant · affiliate link</p>
          </div></article>"""
    side_html = "".join(card(p, tag, "home-feature") for p in side)
    rail = "".join(card(p, tag, "home-trending") for p in trending)
    more_html = "".join(card(p, tag, "home-more") for p in more)
    import banners  # owner's banner images (scripts/ingest_banners.py); absent -> current design unchanged
    tiles = "".join(f'<a class="cat-tile{" cat-tile--photo" if banners.cat_picture(f) else ""}" href="/{f}" data-collection="{e(f)}">'
                    + (banners.cat_picture(f) or f'<img src="{e(src)}" alt="" width="800" height="500" loading="lazy" decoding="async">')
                    + f'<div><b>{e(lbl)}</b><span>{n} {"pick" if n == 1 else "picks"} · {e(", ".join(t[:2]))}</span></div></a>'
                    for f, lbl, n, src, t in cat_tiles)
    hero_pic, seasonal = banners.hero_picture(), banners.seasonal_html()
    def coll_cards(rows):
        return "".join(f'<a class="coll" href="{e(h)}" data-collection="{e(h)}"><small>{e(k)}</small><b>{e(t)}</b><span>{e(s)}</span></a>'
                       for k, t, s, h in rows)
    order = [f"/guides/{slug}.html" for slug in season_guides()]
    now = sorted((c for c in collections_ if c[3] in order), key=lambda c: order.index(c[3]))
    season_html = coll_cards(now)
    colls = coll_cards(c for c in collections_ if c not in now)
    quick = "".join(f'<a href="/{f}">{e(lbl)}</a>' for f, lbl, n, _, _ in cat_tiles)
    total = len(products)
    trust = "".join(f'<li>{L.I["check"]}<span><b>{b}</b>{s}</span></li>' for b, s in [
        ("Live listings, checked", "Every pick is a real, available listing on the store."),
        ("Well rated by buyers", "We only keep products buyers rate highly on the store."),
        ("No paid placements", "Brands can’t pay to appear here."),
        ("Prices from the store", "We never invent prices or discounts; the store shows today’s price.")])
    hero_copy = f"""<p class="gs-kicker">Hand-checked picks from Indian stores</p>
    <h1 class="gs-display">Home decor &amp; devotional finds, <em>checked</em> before we list them.</h1>
    <p class="gs-hero__lede">{total} well-rated products for your home, kitchen, car and daily life. Search, compare, and see today’s price on the store.</p>
    {L.search_form("hero", "Search products or brands", prefill=False)}
    <div class="gs-quick" aria-label="Popular categories">{quick}<a href="/trending.html">Trending today</a></div>"""
    trust_box = f"""<aside class="gs-trust" aria-label="How we pick"><h2>Why trust these picks</h2><ul>{trust}</ul>
    <p class="gs-trust__about">Going Social Deals is an independent site that picks useful home, kitchen, devotional and lifestyle products from Amazon India. We are not the seller: every store link is an affiliate link that opens the store. You order and pay there, and the store handles delivery, returns and refunds. <a href="/affiliate-disclosure.html">Affiliate disclosure</a></p>
    <a class="gs-link-more" href="/about.html#how-we-pick">How we pick {L.I['arrow']}</a></aside>"""
    if hero_pic:  # owner's banner: image hero (text on the calm left side; on phones the image sits above the text)
        hero_html = f"""<section class="gs-hero gs-hero--image">{hero_pic}
<div class="gs-container gs-hero__inner"><div class="gs-hero__copy">
    {hero_copy}
  </div></div></section>
<section class="gs-trustbar"><div class="gs-container">{trust_box.replace('class="gs-trust"', 'class="gs-trust gs-trust--row"')}</div></section>"""
    else:
        hero_html = f"""<section class="gs-hero"><div class="gs-container gs-hero__grid">
  <div>
    {hero_copy}
  </div>
  {trust_box}
</div></section>"""
    body = f"""{hero_html}
{seasonal}

<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">Editor’s picks</p><h2 class="gs-display">Worth a look this week</h2></div>
    <a class="gs-link-more" href="/picks.html">All {total} picks {L.I['arrow']}</a></div>
  <div class="feature">{lead_html}<div class="feature__side">{side_html}</div></div>
</div></section>

{f'''<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">Festival &amp; car guides</p><h2 class="gs-display">Coming up soon</h2></div></div>
  <div class="coll-grid">{season_html}</div>
</div></section>''' if season_html else ''}

{f'''<section class="gs-section"><div class="gs-container rail-wrap">
  <div class="gs-section__head"><div><p class="gs-kicker">Updated daily</p><h2 class="gs-display">Trending today</h2><p>Seasonal, trending and evergreen picks from today’s list.</p></div>
    <div class="rail__nav"><button class="gs-icon-btn" type="button" data-rail-dir="-1" aria-label="Scroll left">‹</button><button class="gs-icon-btn" type="button" data-rail-dir="1" aria-label="Scroll right">›</button>
    <a class="gs-link-more" href="/trending.html">See all {L.I['arrow']}</a></div></div>
  <div class="rail"><div class="rail__track" tabindex="0" aria-label="Trending products">{rail}</div></div>
</div></section>''' if rail else ''}

<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">Browse</p><h2 class="gs-display">Shop by category</h2></div></div>
  <div class="cat-grid">{tiles}</div>
</div></section>

<section class="gs-section" data-recent hidden><div class="gs-container rail-wrap">
  <div class="gs-section__head"><div><h2 class="gs-display">Recently viewed</h2><p>Saved only on this device.</p></div>
    <button class="gs-btn gs-btn--ghost gs-btn--sm" type="button" data-recent-clear>Clear</button></div>
  <div class="rail"><div class="rail__track"></div></div>
</div></section>

{f'''<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">More to explore</p><h2 class="gs-display">More picks</h2></div>
    <a class="gs-link-more" href="/picks.html">Browse all {total} {L.I['arrow']}</a></div>
  <div class="pgrid">{more_html}</div>
</div></section>''' if more_html else ''}

<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">Collections &amp; guides</p><h2 class="gs-display">Start with a shortlist</h2></div></div>
  <div class="coll-grid">{colls}</div>
</div></section>

<section class="gs-section"><div class="gs-container">
  <div class="gs-section__head"><div><p class="gs-kicker">Our method</p><h2 class="gs-display">How a product gets on this site</h2></div>
    <a class="gs-link-more" href="/about.html#how-we-pick">Read the full method {L.I['arrow']}</a></div>
  <div class="steps3"><div><h3>We shortlist popular products</h3><p>Things people in India actually buy, from brands and sellers with a track record.</p></div>
    <div><h3>We check every listing</h3><p>It must be live, available and well rated by buyers on the store before it appears here.</p></div>
    <div><h3>You check today’s price</h3><p>Prices change often, so every pick links to the store page with the live price.</p></div></div>
</div></section>

<section class="gs-section"><div class="gs-container"><div class="gs-band">
  <div><h2 class="gs-display">Get new picks on Telegram</h2><p>Join the free channel for new finds and genuine price drops. Leave any time.</p></div>
  <a class="gs-btn" href="{L.TELEGRAM}" target="_blank" rel="noopener">{L.I['tg']}Join @goingsocial</a>
</div></div></section>"""
    lds = [{"@context": "https://schema.org", "@type": "Organization", "name": L.NAME, "url": L.SITE_URL + "/",
            "publishingPrinciples": L.SITE_URL + "/how-we-write-guides.html",
            "logo": L.SITE_URL + "/icon.png",
            "parentOrganization": {"@type": "Organization", "@id": "https://goingsocial.netlify.app/#org", "name": "Going Social", "url": "https://goingsocial.netlify.app/"}, "sameAs": L.same_as()},
           {"@context": "https://schema.org", "@type": "WebSite", "name": L.NAME, "url": L.SITE_URL + "/", "inLanguage": "en-IN",
            "potentialAction": {"@type": "SearchAction", "target": {"@type": "EntryPoint", "urlTemplate": L.SITE_URL + "/search.html?q={search_term_string}"},
                                "query-input": "required name=search_term_string"}}]
    return L.page(title=HOME_TITLE,
                  desc="Handpicked home, kitchen, devotional and lifestyle finds from Amazon India, checked before we list them. Compare picks and see today’s price on the store.",
                  path="/", body=body, nav=nav, active="/", lds=lds,
                  head_more='\n<meta name="p:domain_verify" content="473f9920ff0e4c8be7f17c556f524c86"/>' + banners.hero_preload())


# ------------------------------------------------------------------ product detail

def cat_page_of(p):
    for f, cats, _, _, lbl, _ in CATEGORY_PAGES:
        if f != "devotional.html" and p["category"] in cats and (SITE / f).exists():
            return f, lbl
    for f, cats, _, _, lbl, _ in CATEGORY_PAGES:
        if p["category"] in cats and (SITE / f).exists():
            return f, lbl
    return "picks.html", "All picks"


def credit_html(img):
    """CC attribution under a representative photo (TASL: title, author, source, licence) + the 'not exact' note."""
    if (img or {}).get("kind") != "representative":
        return ""
    return f'<p class="pd__credit">Similar item shown, not the exact product. {credit_line(img)} · <a href="/image-credits.html">Image credits</a></p>'


def credit_line(img):
    import product_images as pi
    title, creator, lic, lic_url, src = pi.credit_parts(img)
    lic_html = f'<a href="{e(lic_url)}" rel="license nofollow noopener" target="_blank">{e(lic)}</a>' if lic_url.startswith("https://") else e(lic)
    src_html = f' (<a href="{e(src)}" rel="nofollow noopener" target="_blank">source</a>)' if src.startswith("https://") else ""
    return f'Photo: “{e(title)}”{(" by " + e(creator)) if creator else ""}, {lic_html}, via Openverse{src_html}; resized.'


def image_credits_page(products, nav):
    """/image-credits.html: every licensed representative photo with its attribution (noindex, not in the sitemap)."""
    rows = []
    for p in products:
        img = image_for(p)
        if (img or {}).get("kind") == "representative":
            rows.append(f'<li><a href="{ppath(pkey(p))}">{e(p["title"][:80])}</a>: {credit_line(img)}</li>')
    inner = ("<p>Some product cards show a <strong>similar item</strong> photo when we don't have a photo of the exact "
             "product. These photos are openly licensed (CC0, Public Domain or CC BY) and found through Openverse; they are "
             "resized, and always labelled “Similar item”. The exact product photos are on the store page.</p>"
             + (f"<ul>{''.join(rows)}</ul>" if rows else "<p>No similar-item photos are in use right now.</p>"))
    try:  # topic photos behind the buying guides' Pinterest pins (scripts/guide_photos.py)
        import guide_photos
        gp = guide_photos.load()
        def pin_page(key):   # "<guide>--v2" -> the guide page, "cat-<page>" -> the category page
            if key.startswith("cat-"):
                return f"/{key[4:]}.html"
            return f"/guides/{key.split('--v', 1)[0]}.html"
        pins = [f'<li><a href="{e(pin_page(s))}">{e(s.split("--v", 1)[0].removeprefix("cat-").replace("-", " "))}</a>: '
                f'{e(guide_photos.credit(p))} '
                f'(<a href="{e(p["license_url"] or p["landing"])}" rel="nofollow">licence</a>, '
                f'<a href="{e(p["landing"])}" rel="nofollow">source</a>), cropped, text added</li>'
                for s, p in sorted(gp["photos"].items()) if guide_photos.photo(s, gp)]
        if pins:
            inner += ("<h2>Pinterest pins for our guides</h2><p>Each guide's Pinterest pin shows an openly licensed photo "
                      "of the guide's topic (not of a specific product on sale).</p>" + f"<ul>{''.join(pins)}</ul>")
    except Exception:  # noqa: BLE001
        pass
    return prose_page("/image-credits.html", f"Image credits | {L.NAME}",
                      "Credits and licences for the openly licensed similar-item photos shown on Going Social Deals.",
                      "Image credits", "Credits", inner, nav, robots="noindex, follow")


def wishlink_cta(p):
    """Secondary button on product pages: the Formless Realm reel on Wishlink that features this product."""
    post = wishlink_post_for(p.get("asin"))
    if not post:
        return ""
    return (f'<a class="gs-btn gs-btn--outline gs-btn--block" style="margin-top:8px" href="{e(post["url"])}" target="_blank" '
            f'rel="sponsored nofollow noopener" lang="hi">Formless Realm की Wishlink रील में देखें</a>')


def detail_page(p, tag, related, nav):
    import product_images as pi
    k, img, brand, typ = pkey(p), image_for(p), brand_of(p), type_label(p)
    cf, clbl = cat_page_of(p)
    ed = EDITORIAL.get(p.get("asin"), {})
    added = ADDED.get(k)
    vp = verified_price(p)
    crumbs = [("Home", "/"), (clbl, "/" + cf), (p["title"][:60] + ("…" if len(p["title"]) > 60 else ""), None)]
    why = (f'<p>{e(ed["why"])}</p><p class="pd__fine">From our guide: <a href="/{e(ed["guide"])}">{e(ed["guide_title"])}</a></p>'
           if ed.get("why") else
           '<p>It passed the checks every pick goes through: a live listing that is available and well rated by buyers on the store when we checked. '
           '<a href="/about.html#how-we-pick">How we pick</a></p>')
    facts = [("Category", f'<a href="/{e(cf)}">{e(p["category"])}</a>'), ("Type", e(typ))]
    if brand:
        facts.append(("Brand", e(brand)))
    facts.append(("Store", e(store_label(p))))
    if added:
        facts.append(("Listing checked", dt.date.fromisoformat(added[:10]).strftime("%-d %b %Y")))
    price = (f'<p class="pcard__price">₹{vp[0]:,}<small>verified {vp[2]:%-d %b, %H:%M}</small></p>' if vp else "")
    rel = "".join(card(r, tag, "detail-related") for r in related)
    note = PRODUCT_NOTES.get(p.get("asin")) or {}
    note_html = check_html = fq_html = ""
    fq_ld = None
    if note:
        note_html = (f'<div class="pd__box"><h2>About this product</h2><p>{e(note["summary"])}</p>'
                     '<h3 class="pd__sub">Good for</h3><ul class="pd__list">'
                     + "".join(f"<li>{e(x)}</li>" for x in note["good_for"]) + "</ul></div>")
        check_html = ('<div class="pd__box"><h2>Check before you buy</h2><ul class="pd__list">'
                      + "".join(f"<li>{e(x)}</li>" for x in note["check"]) + "</ul></div>")
        fq_html, fq_ld = faq_block(note["faq"], "Questions buyers ask")
    guide_links = [(h, l) for h, l in CATEGORY_GUIDES.get(cf, []) if (SITE / h.lstrip("/")).exists()][:4]
    guides_html = ('<div class="gs-container"><p class="gs-pagehead__guides">Before you buy, read: '
                   + " · ".join(f'<a href="{e(h)}">{e(l)}</a>' for h, l in guide_links) + "</p></div>") if guide_links else ""
    abs_img = L.SITE_URL + img["image_url"] if img["image_url"].startswith("/") else img["image_url"]
    body = f"""<div class="gs-container">
  {L.crumbs(crumbs)}
  <div class="pd" data-key="{e(k)}">
    <div class="pd__media">{pi.media_html(img, p['title'], eager=True, note=pi.store_note(store_label(p)))}{credit_html(img)}</div>
    <div class="pd__info">
      <div class="pd__meta">{f'<span class="pd__tag">{e(brand)}</span>' if brand else ''}<span class="pd__tag">{e(typ)}</span><a class="pd__tag" href="/{e(cf)}">{e(p['category'])}</a></div>
      <h1>{e(p['title'])}</h1>
      <p class="pd__lede">{e(p.get('blurb', ''))}</p>{price}
      <div class="pd__box pd__cta">
        <a class="gs-btn gs-btn--primary gs-btn--block" href="{e(affiliate_url(p, tag))}" target="_blank" rel="sponsored nofollow noopener" lang="hi">{e(buy_label(p))}</a>
        <p class="pd__fine">Sold and shipped by the merchant on {e(store_label(p))}, which shows today’s price. You pay the store, and the store handles delivery, returns and refunds. Affiliate link · <a href="/affiliate-disclosure.html">Affiliate disclosure</a></p>
        {wishlink_cta(p)}
        <div class="pd__row"><button class="gs-btn gs-btn--outline gs-btn--sm" type="button" data-save="{e(k)}" aria-pressed="false">{L.I['heart']}Save</button>
          <button class="gs-btn gs-btn--outline gs-btn--sm" type="button" data-share="{L.SITE_URL}{ppath(k)}" data-title="{e(p['title'])}">{L.I['share']}Share</button></div>
      </div>
      {note_html}<div class="pd__box"><h2>Why it’s on our list</h2>{why}</div>
      {f'<div class="pd__box"><h2>May suit</h2><p>{e(ed["best_for"])}.</p></div>' if ed.get('best_for') else ''}{check_html}
      <div class="pd__box"><h2>Details</h2><dl class="pd__facts">{''.join(f'<dt>{a}</dt><dd>{b}</dd>' for a, b in facts)}</dl>
        <p class="pd__fine" style="margin-top:12px">Specifications, photos and reviews are on the store page.</p></div>
    </div>
  </div>
</div>
{f'<div class="gs-container">{fq_html}</div>' if fq_html else ''}{guides_html}
{f'''<section class="gs-section gs-section--rule"><div class="gs-container rail-wrap">
  <div class="gs-section__head"><div><h2 class="gs-display">You may also like</h2></div><a class="gs-link-more" href="/{e(cf)}">More in {e(clbl)} {L.I['arrow']}</a></div>
  <div class="rail"><div class="rail__track" tabindex="0" aria-label="Related products">{rel}</div></div></div></section>''' if rel else ''}
<section class="gs-section" data-recent hidden><div class="gs-container rail-wrap">
  <div class="gs-section__head"><div><h2 class="gs-display">Recently viewed</h2><p>Saved only on this device.</p></div>
    <button class="gs-btn gs-btn--ghost gs-btn--sm" type="button" data-recent-clear>Clear</button></div>
  <div class="rail"><div class="rail__track"></div></div></div></section>"""
    # No Product JSON-LD: Google requires offers, review or aggregateRating for a valid Product item, and we have
    # none we may show (Amazon prices/ratings only via PA-API). BreadcrumbList only. (OpenSEO audit, 29 Nov 2026)
    title = f"{PAGE_TITLES.get(k) or short_title(p['title'], 38)} | {L.NAME}"  # <= 60 chars with the brand
    desc = clip(f"{short_title(p['title'], 60)}: {p.get('blurb', '')} Hand-checked on {store_label(p)}; see today’s price on the store.", 160)
    return L.page(title=title, desc=desc, path=ppath(k), body=body, nav=nav, active="/" + cf,
                  robots=None if product_indexable(p) else "noindex, follow", og_image=OG.get(k) or abs_img, og_type="product",
                  lds=[L.crumbs_ld(crumbs, ppath(k))] + ([fq_ld] if fq_ld else []),
                  body_attrs=f' data-product="{e(k)}" data-category="{e(p["category"])}"')


# ------------------------------------------------------------------ guides built from the live catalogue
# Car dashboard idols: the "Best for / Why" lines below use only facts in each product's own title/blurb (size,
# material, deity) plus general fitting and safety advice. A product that leaves the catalogue drops out by itself;
# with fewer than 3 listed idols the guide is not written (and is removed if it existed).
CAR_GUIDE_PICKS = [
    ("B0C5MT21KB", "Neodrift Ganesh idol, 24kt gold & 999 silver plated", "A new car, or a gift for one",
     "Plated in gold and silver as listed by the brand. Ganesha is traditionally worshipped at new beginnings, which is why many families place one in a new car."),
    ("B07XJYFM5V", "Gold-plated apple-shaped Ganesha idol", "A rounded Ganesha that is easy to dust",
     "A compact, gold-plated Ganesha with a rounded shape and no thin parts that snap off. Check the height on the store page."),
    ("B084FFQK38", "U&U Lord Shiva idol, double-sided acrylic (about 3 in)", "Seeing Mahadev from both front seats",
     "Double-sided acrylic, about 3 inches tall as listed. Acrylic is light, so it puts less load on the adhesive."),
    ("B0D9KB25P5", "Shiva The Protector Mahadev statue, 12.7 cm", "A wide dashboard, or a desk later",
     "12.7 cm (about 5 inches) as listed, so it suits a wide dashboard. It also works as a home or office showpiece."),
    ("B0CFDWCYLQ", "Panchmukhi Hanuman idol for dashboard, home or office", "Devotees of the Panchmukhi form",
     "The five-faced Panchmukhi Hanuman, listed for car dashboard, home or office."),
    ("B0F2SJKH5J", "Hanuman Ji & Ganesha idol for car dashboard", "Families who pray to both",
     "Hanuman Ji and Ganesha in one showpiece, so the dashboard holds one piece instead of two."),
    ("B0CYHG36QS", "House of Wemy Hanuman Ji idol, 2.75 in", "Small dashboards",
     "About 2.75 inches tall and gold plated as listed; small enough for a narrow dashboard or a desk."),
]
CAR_GUIDE_H1 = "How to stick an idol on a car dashboard, and which one to choose"
CAR_GUIDE_FAQ = [
    ("Where should I place a dashboard idol?",
     "Keep it low on the dashboard where it does not block your view of the road, and never on or near the airbag cover, because an airbag can throw objects when it opens."),
    ("How do I fix an idol so it does not fall?",
     "Remove dust and polish from the spot, let it dry, cover the whole base with double-sided foam tape, press firmly for about 30 seconds and leave it for a day. Many dashboard idols come with tape; check the store page."),
    ("How do I stick an idol on a textured or curved dashboard?",
     "Tape needs a flat contact. Look for the flattest hard patch and use a thicker foam tape, which fills a light texture. On a soft, leather-like or strongly curved surface no tape holds well for long, so choose a very light idol or another place."),
    ("Which way should the idol face?",
     "Families differ. Some keep the idol facing the people in the car, others facing the road in the direction of travel. This is custom, not a safety rule, so follow what your family does."),
    ("Will the adhesive damage my dashboard?",
     "Tape usually peels off a hard plastic dashboard. Remove it slowly; warming it with a hair dryer on a low setting softens the glue. Textured or soft-touch dashboards can mark, so test a hidden spot first."),
    ("How do I clean a gold- or silver-plated idol?",
     "Wipe it with a soft dry cloth. Avoid metal polish, scrubbing and chemical cleaners, which can wear through thin plating."),
]


def car_guide(products, tag, nav, site=None):
    """Write guides/car-dashboard-idols.html from the listed idols. Returns the page path or None."""
    site = site or SITE
    target = site / "guides" / "car-dashboard-idols.html"
    by_asin = {pkey(x): x for x in products if x.get("category") == "Car Dashboard Idols"}
    picks = [(by_asin[a], name, best, why) for a, name, best, why in CAR_GUIDE_PICKS if a in by_asin]
    if len(picks) < 3:
        if target.exists():
            target.unlink()
        return None
    path = "/guides/car-dashboard-idols.html"
    title = f"How to stick an idol on a car dashboard | {L.NAME}"
    desc = ("Clean, dry, press, wait: how to stick an idol on a car dashboard so it stays, which tape to use, where it is "
            "safe from the airbag, and how to remove it.")
    crumbs = [("Home", "/"), ("Guides", "/guides.html"), ("Car dashboard idols", None)]
    rows = "".join(f'<tr><th scope="row"><a href="#p-{e(pkey(x))}">{e(n)}</a></th><td data-label="Best for">{e(b)}</td>'
                   f'<td data-label="Why it\'s on the list">{e(w)}</td></tr>' for x, n, b, w in picks)
    cards = "".join(f'<div id="p-{e(pkey(x))}">{card(x, tag, "guide-car-idols")}</div>' for x, *_ in picks)
    fq_html, fq_ld = faq_block(CAR_GUIDE_FAQ, "Frequently asked questions")
    banner = guide_images.banner_for("car-dashboard-idols", CAR_GUIDE_H1)
    hero = (f'<img class="gs-guide-hero" src="{banner}" width="1200" height="675" alt="{e(CAR_GUIDE_H1)}" '
            'decoding="async">' if banner else "")
    body = f"""<div class="gs-container">{L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">Guide</p><h1 class="gs-display">{e(CAR_GUIDE_H1)}</h1>
    <p>Clean the spot, let it dry, use double-sided foam tape cut to the size of the base, press hard for 30 seconds, and leave it for a day before you drive. Keep the idol low and away from the airbag. The steps, the right tape for your dashboard and a short list of idols are below.</p>
    <p class="gs-pagehead__tip">Contains affiliate links. Prices change daily, so we link to the store for today's price.</p>{guide_pair_link('car-dashboard-idols', site)}{hero}</div>
  <div class="gs-prose" style="max-width:none">
  <h2 id="how-to-stick">How to stick the idol, step by step</h2>
  <ol>
    <li><strong>Pick the spot.</strong> Choose a flat, hard part of the dashboard, low and out of your view of the road. Never use the airbag cover (often marked SRS or AIRBAG) or the area right around it.</li>
    <li><strong>Clean it.</strong> Tape does not hold on dust or dashboard polish. Wipe the spot and the idol's base with a little isopropyl alcohol mixed with water, then let both dry. Test the mix on a hidden corner first.</li>
    <li><strong>Cut the tape.</strong> Use double-sided foam tape and cover the whole base, not just the middle.</li>
    <li><strong>Press.</strong> Put the idol down once and press firmly for about 30 seconds. Lifting it and sticking it again weakens the tape.</li>
    <li><strong>Wait.</strong> Leave it for a day if you can. 3M's data for one of its VHB foam tapes gives about 50% of full strength after 20 minutes, 90% after 24 hours and 100% after 72 hours, at room temperature.</li>
    <li><strong>Check it.</strong> Give it a light push every few weeks, more often in summer, when a parked car gets very hot.</li>
  </ol>
  <h2>Which tape or pad to use</h2>
  <div class="gs-table-wrap"><table class="gs-table"><caption>Ways to fix a dashboard idol</caption>
    <thead><tr><th scope="col">Method</th><th scope="col">Good for</th><th scope="col">Keep in mind</th></tr></thead>
    <tbody>
    <tr><th scope="row">Double-sided foam tape</th><td data-label="Good for">Most idols on a smooth, hard dashboard</td><td data-label="Keep in mind">Holds firmly, so it takes patience to remove.</td></tr>
    <tr><th scope="row">Reusable gel pad or putty</th><td data-label="Good for">Small, light idols you may want to move</td><td data-label="Keep in mind">Weaker hold. Dust makes it slip, so check it often.</td></tr>
    <tr><th scope="row">Non-slip mat</th><td data-label="Good for">Placing an idol only while parked</td><td data-label="Keep in mind">The idol is not fixed and can fly off when you brake, so do not drive with it.</td></tr>
    <tr><th scope="row">Super glue</th><td data-label="Good for">We do not suggest it</td><td data-label="Keep in mind">It can mark the plastic, and the idol may not come off cleanly.</td></tr>
    </tbody></table></div>
  <h2 id="quick-answer">Which idol to choose</h2>
  <div class="gs-table-wrap"><table class="gs-table qa-table"><caption>Our shortlist, from the idols we currently list</caption>
    <thead><tr><th scope="col">Idol</th><th scope="col">Best for</th><th scope="col">Why it's on the list</th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <h2>Size, place and material</h2>
  <ul>
    <li><strong>Measure the flat space.</strong> Dashboard idols in our list run from about 2.75 inches (7 cm) to 12.7 cm. Anything that rises into your view of the road is too tall; the store page lists the exact size.</li>
    <li><strong>Pick the place before the idol.</strong> The centre of the dashboard or the passenger side, kept low, works in most cars. Never put it on the airbag cover (often marked SRS or AIRBAG).</li>
    <li><strong>Material decides the weight.</strong> Acrylic is light and does not rust. Metal and gold- or silver-plated idols look richer but are heavier, so they need a bigger base and stronger tape. Resin shows fine detail but can chip.</li>
    <li><strong>Choose the form you pray to.</strong> Ganesha is traditionally worshipped at new beginnings, Hanuman for strength and protection, and Shiva by Mahadev devotees. Combined idols save space if your family prays to more than one.</li>
  </ul>
  </div>
  <h2 class="gs-display" style="margin-top:32px">The idols on our shortlist</h2>
  <div class="pgrid">{cards}</div>
  {fq_html}
  <p class="gs-note">Sizes and materials are as listed by the sellers on Amazon India. Prices and availability change often; check the store page before buying. We are not the seller.</p>
</div>"""
    org = {"@type": "Organization", "name": L.NAME, "url": L.SITE_URL + "/", "publishingPrinciples": L.SITE_URL + "/how-we-write-guides.html"}
    article = {"@context": "https://schema.org", "@type": "Article", "headline": CAR_GUIDE_H1,
               "description": desc, "author": org, "publisher": org, "mainEntityOfPage": L.SITE_URL + path,
               "datePublished": "2026-11-29", "inLanguage": "en-IN",
               "dateModified": content_date(path, [CAR_GUIDE_H1, desc, CAR_GUIDE_PICKS, CAR_GUIDE_FAQ, [pkey(x) for x, *_ in picks]])}
    if banner:
        article["image"] = [L.SITE_URL + banner]
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(L.page(title=title, desc=desc, path=path, body=body, nav=nav, active="/guides.html", og_type="article",
                             og_image=(L.SITE_URL + banner) if banner else None,
                             head_more=guide_alternates("car-dashboard-idols", "en", site),
                             lds=[L.crumbs_ld(crumbs, path), article, fq_ld]))
    return path


GUIDE_TEXT = {
    "en": {"lang": "en-IN", "home": "Home", "guides": "Guides", "kicker": "Guide", "quick": "Quick answer", "choose": "How to choose",
           "best": "Best for", "why": "Why it's on the list", "shortlist": "The products on our shortlist", "faq": "Frequently asked questions",
           "tip": "Contains affiliate links. Prices change daily, so we link to the store for today's price.",
           "by": "By the Going Social Deals team", "updated": "Updated", "how": "How we write guides",
           "note": "Prices and availability change often; check the store page before buying. We are not the seller."},
    "hi": {"lang": "hi-IN", "home": "होम", "guides": "गाइड", "kicker": "गाइड · हिंदी", "quick": "छोटा जवाब", "choose": "कैसे चुनें",
           "best": "किसके लिए सही", "why": "सूची में क्यों", "shortlist": "हमारी सूची के उत्पाद", "faq": "अक्सर पूछे जाने वाले सवाल",
           "tip": "इस पेज पर affiliate links हैं। कीमत रोज़ बदलती है, इसलिए आज की कीमत के लिए हम store का link देते हैं।",
           "by": "Going Social Deals टीम", "updated": "अपडेट", "how": "हम गाइड कैसे लिखते हैं",
           "note": "कीमत और स्टॉक बदलते रहते हैं; खरीदने से पहले store पेज देखें। हम विक्रेता नहीं हैं।"},
}


def sitemap_ok(path):
    """A page belongs in the sitemap only if it exists and carries no robots noindex."""
    try:
        t = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return not re.search(r'<meta[^>]+name="robots"[^>]+content="[^"]*noindex', t, re.I)


def content_date(key, payload, today=None):
    """Date the content behind `key` last really changed (stored hash). Honest dateModified / sitemap lastmod:
    a rebuild that changes nothing keeps the old date (fake freshness is a spam signal)."""
    import hashlib
    path = Path(__file__).resolve().parent.parent / "data" / "seo" / "content-dates.json"
    h = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()[:16]
    db = gs.load_json(path, {})
    cur = db.get(key)
    if not cur or cur.get("hash") != h:
        cur = {"hash": h, "date": str(today or dt.date.today())}
        db[key] = cur
        gs.save_json(path, db)
    return cur["date"]


def lastmod_payload(page, html_text):
    """What counts as a real change of a page for the sitemap: its own words, not the parts every build reshuffles.
    Rotating product cards, filter counts, related links and "checked on" dates made 300+ pages look new every day
    (Dec 2026), and Google ignores lastmod values it cannot trust. Listing pages (site root) also count which
    products they show; on guides and product pages the cards are only suggestions."""
    m = re.search(r"<main\b.*?</main>", html_text, re.S)
    t = m.group(0) if m else html_text
    keys = [] if "/" in page else sorted(set(re.findall(r'<article class="pcard"[^>]*?data-key="([^"]+)"', t)))
    for rx in (r'<article class="pcard".*?</article>', r"<(script|style)\b.*?</\1>", r'<label class="fopt".*?</label>',
               r'<section class="gs-related.*?</section>'):
        t = re.sub(rx, " ", t, flags=re.S)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"Listing checked\s+\d{1,2} \w+ \d{4}", " ", t)
    t = re.sub(r"\d{4}-\d\d-\d\d|\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}", " ", t)
    t = re.sub(r"\b\d+ (?=(?:picks?|products?|guides?|items?|coupons?|offers?)\b)", " ", t)
    return [" ".join(t.split()), keys]


def guide_pair(slug, site=None):
    """(slug, language) of the same guide in the other language, or None. Only a pair whose page exists counts."""
    site = site or SITE
    other = None
    for x in guide_data.GUIDES:
        if x["slug"] == slug and x.get("pair"):
            other = (x["pair"], "en")
        elif x.get("pair") == slug:
            other = (x["slug"], "hi")
    return other if other and (site / "guides" / f"{other[0]}.html").exists() else None


def guide_alternates(slug, lang="en", site=None):
    """hreflang tags of a guide with a Hindi/English pair, so Google treats the two pages as one guide in two
    languages and not as competitors. Both pages carry the same set (Google ignores one-sided hreflang)."""
    other = guide_pair(slug, site)
    if not other:
        return ""
    urls = {lang: slug, other[1]: other[0]}
    tag = '\n<link rel="alternate" hreflang="{}" href="{}/guides/{}.html">'.format
    return "".join(tag(f"{k}-IN", L.SITE_URL, urls[k]) for k in ("en", "hi")) + tag("x-default", L.SITE_URL, urls["en"])


def guide_pair_link(slug, site=None):
    """'Read this in Hindi/English' line for a guide that has the same topic in the other language ("" otherwise)."""
    other = guide_pair(slug, site)
    if not other:
        return ""
    label = "यह गाइड हिंदी में पढ़ें" if other[1] == "hi" else "Read this guide in English"
    lang = "hi" if other[1] == "hi" else "en"
    return f'<p class="gs-pagehead__guides"><a href="/guides/{other[0]}.html" hreflang="{lang}" lang="{lang}">{label} →</a></p>'


def llms_txt(pages, site=None):
    """/llms.txt for AI search engines: what the site is + every indexable page with its own title/description."""
    site = site or SITE
    def meta(p):
        try:
            t = (site / (p or "index.html")).read_text(encoding="utf-8")
        except OSError:
            return None
        ti = re.search(r"<title>(.*?)</title>", t, re.S)
        d = re.search(r'<meta name="description" content="([^"]*)"', t)
        name = html.unescape(ti.group(1)).replace(f" | {L.NAME}", "").strip() if ti else p
        return f"- [{name}]({L.SITE_URL}/{p}): {html.unescape(d.group(1)) if d else ''}"
    groups = {"Key pages": [], "Buying guides (English)": [], "Buying guides (Hindi / हिंदी)": [], "Product pages": [], "Other": []}
    hindi = {f"guides/{x['slug']}.html" for x in guide_data.GUIDES if x.get("lang") == "hi"} | {"hindi-guides.html"}
    for p in dict.fromkeys(pages):
        line = meta(p)
        if not line:
            continue
        if p in hindi:
            groups["Buying guides (Hindi / हिंदी)"].append(line)
        elif p.startswith("guides/") or p in ("guides.html", "fake-discount-guide.html", "bank-offer-calculator.html"):
            groups["Buying guides (English)"].append(line)
        elif p.startswith("p/"):
            groups["Product pages"].append(line)
        elif p in ("about.html", "how-we-write-guides.html", "affiliate-disclosure.html", "terms.html", "privacy.html"):
            groups["Other"].append(line)
        else:
            groups["Key pages"].append(line)
    head = (f"# {L.NAME}\n\n> Hand-picked Amazon India products for home, devotion, kitchen and car, with plain buying guides in "
            "English and Hindi. We do not publish prices: prices change daily and are shown live on the store. "
            "Links are affiliate links (as an Amazon Associate we earn from qualifying purchases).\n\n"
            "We do not claim to have tested products; product facts come from the brands' listings, and buying advice is general. "
            "Vastu and religious customs are described as traditions.\n")
    return head + "".join(f"\n## {k}\n\n" + "\n".join(v) + "\n" for k, v in groups.items() if v)


def llms_full_txt(pages, site=None):
    """/llms-full.txt: the readable text of every guide (main content only), for AI answer engines."""
    site = site or SITE
    out = [f"# {L.NAME}: buying guides (full text)\n\nSource: {L.SITE_URL}/ . Product facts are as listed by sellers on "
           "Amazon India; prices are never stated (they change daily). Links on the site are affiliate links.\n"]
    for p in dict.fromkeys(pages):
        if not (p.startswith("guides/") or p in ("fake-discount-guide.html",)):
            continue
        try:
            t = (site / p).read_text(encoding="utf-8")
        except OSError:
            continue
        m = re.search(r"<main\b.*?</main>", t, re.S)
        body = m.group(0) if m else t
        body = re.sub(r"<(script|style|nav|svg|button)[^>]*>.*?</\1>", " ", body, flags=re.S)
        body = re.sub(r"<(h[1-3])[^>]*>", "\n\n## ", body)
        body = re.sub(r"<li[^>]*>", "\n- ", body)
        body = re.sub(r"<(p|tr|summary|details)[^>]*>", "\n", body)
        body = html.unescape(re.sub(r"<[^>]+>", " ", body))
        body = re.sub(r"[ \t]+", " ", body)
        body = re.sub(r"\n\s*\n+", "\n\n", body).strip()
        out.append(f"\n---\n\nURL: {L.SITE_URL}/{p}\n\n{body}\n")
    return "".join(out)


def related_guides(g, site=None, n=4):
    """'More guides' cards: same category page first, then the same language, then the rest (existing pages only)."""
    site = site or SITE
    lang = g.get("lang", "en")
    others = [x for x in guide_data.GUIDES if x["slug"] != g["slug"] and x["slug"] != g.get("pair")
              and (site / "guides" / f"{x['slug']}.html").exists()]
    others.sort(key=lambda x: (not set(x.get("link_from", [])) & set(g.get("link_from", [])), x.get("lang", "en") != lang))
    pick = others[:n]
    if not pick:
        return ""
    head = "और गाइड पढ़ें" if lang == "hi" else "More buying guides"
    hi_attr = ' lang="hi"'
    cards = "".join(f'<a class="coll" href="/guides/{e(x["slug"])}.html"{hi_attr if x.get("lang") == "hi" else ""}>'
                    f'<small>{"गाइड" if x.get("lang") == "hi" else "Guide"}</small><b>{e(x["h1"])}</b><span>{e(x["desc"])}</span></a>' for x in pick)
    # Our own free pages on the same subject: useful to the reader, and Google finds them through these guides.
    free = ""
    if re.search(r"shiv|mahadev|trishul|rudraksh", g["slug"]):
        base = "https://goingsocial.netlify.app/apps"
        free = (f'<p class="gs-note">हमारे मुफ़्त पेज: <a href="{base}/hi/mahadev-wallpaper/">महादेव वॉलपेपर डाउनलोड</a>, <a href="{base}/hi/shiv-mantra-arth-sahit/">शिव मंत्र हिंदी अर्थ सहित</a></p>'
                if lang == "hi" else
                f'<p class="gs-note">Free from us: <a href="{base}/hi/mahadev-wallpaper/" hreflang="hi">Mahadev wallpapers to download</a>, <a href="{base}/hi/shiv-mantra-arth-sahit/" hreflang="hi">Shiv mantras with meaning (Hindi)</a>, <a href="{base}/shivoham/">the Shivoham app</a></p>')
    return f'<section class="gs-related-guides"><h2 class="gs-display">{head}</h2><div class="coll-grid" style="max-width:none">{cards}</div>{free}</section>'


def hindi_hub(nav, site=None):
    """/hindi-guides.html: every Hindi guide on one indexable page (lang hi-IN). Returns the path or None."""
    site = site or SITE
    items = [x for x in guide_data.GUIDES if x.get("lang") == "hi" and (site / "guides" / f"{x['slug']}.html").exists()]
    target = site / "hindi-guides.html"
    if len(items) < 3:
        if target.exists():
            target.unlink()
        return None
    path = "/hindi-guides.html"
    crumbs = [("होम", "/"), ("हिंदी गाइड", None)]
    cards = "".join(f'<a class="coll" href="/guides/{e(x["slug"])}.html"><small>गाइड</small><b>{e(x["h1"])}</b><span>{e(x["desc"])}</span></a>' for x in items)
    shops = [h for h in HINDI_CATEGORY_PAGES if (site / h["file"]).exists()]
    shop_html = ('<h2 class="gs-display">हिंदी में खरीदें</h2><div class="coll-grid" style="max-width:none">'
                 + "".join(f'<a class="coll" href="/{h["file"]}"><small>श्रेणी</small><b>{e(h["h1"])}</b><span>{e(h["desc"])}</span></a>' for h in shops)
                 + "</div>") if shops else ""
    body = f"""<div class="gs-container">{L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">हिंदी गाइड</p><h1 class="gs-display">खरीदारी से पहले: हिंदी गाइड</h1>
    <p>घर, पूजा, रसोई और गाड़ी के सामान के लिए आसान हिंदी में गाइड: क्या देखें, कौन सा साइज़ लें, कहाँ लगाएं, और कौन से सवाल लोग सबसे ज़्यादा पूछते हैं।</p></div>
  {shop_html}<h2 class="gs-display" style="margin-top:24px">गाइड</h2>
  <div class="coll-grid" style="max-width:none">{cards}</div>
  <p class="gs-note">हर गाइड में हमारी सूची के उत्पादों के लिंक हैं (affiliate links)। कीमत और स्टॉक store पेज पर देखें।</p>
</div>"""
    ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": "हिंदी गाइड", "inLanguage": "hi-IN",
          "url": L.SITE_URL + path, "hasPart": [{"@type": "Article", "headline": x["h1"], "url": f"{L.SITE_URL}/guides/{x['slug']}.html"} for x in items]}
    target.write_text(L.page(title=f"हिंदी खरीदारी गाइड: घर, पूजा, रसोई | {L.NAME}", path=path, body=body, nav=nav, lang="hi-IN",
                             desc="घर, पूजा, रसोई और गाड़ी के सामान के लिए आसान हिंदी खरीदारी गाइड: क्या देखें, साइज़, दिशा और आम सवालों के जवाब।",
                             active="/guides.html", lds=[L.crumbs_ld(crumbs, path), ld]))
    return path


def own_apps():
    """data/our-apps.json: pages of the owner's own app and game sites (url, name)."""
    f = ROOT / "data" / "our-apps.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else []


def apps_sitemap(site=None):
    """/apps-sitemap.xml: the owner's app and game pages. Google never fetched the sitemap on their own web.app host (28 Dec
    2026 on), but reads files here; both sites are verified by the same Search Console account, which allows this."""
    ((site or SITE) / "apps-sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{e(x['url'])}</loc></url>\n" for x in own_apps()) + "</urlset>\n", encoding="utf-8")
    f = ROOT / "data" / "cinevia-pages.json"  # Cinevia's OTT lists, same reason
    urls = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    ((site or SITE) / "cinevia-sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "".join(f"<url><loc>{e(u)}</loc></url>\n" for u in urls) + "</urlset>\n", encoding="utf-8")


def all_pages_hub(pages, nav, site=None):
    """/all-pages.html: plain links to every indexable page. The footer of every page links here, so a crawler reaches
    any page (stories and product notes had as few as one inbound link) in two clicks. Returns the page's file name."""
    site = site or SITE
    groups = [("Shop and information", []), ("Buying guides", []), ("Coupons", []), ("Products", []), ("Visual stories", [])]
    slot = {"guides": 1, "coupons": 2, "p": 3, "stories": 4}
    for p in dict.fromkeys(pages):
        f = site / (p or "index.html")
        if p == "all-pages.html" or not sitemap_ok(f):
            continue
        t = f.read_text(encoding="utf-8")
        m = re.search(r"<h1\b[^>]*>(.*?)</h1>", t, re.S) or re.search(r"<title>(.*?)</title>", t, re.S)
        name = "Home" if not p else " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split()) if m else p
        groups[slot.get(p.split("/")[0], 0) if "/" in p else 0][1].append((p, name or p))
    inner = "".join(f'<h2>{e(h)}</h2><ul>' + "".join(f'<li><a href="/{e(p)}">{e(n)}</a></li>' for p, n in items) + "</ul>"
                    for h, items in groups if items)
    inner += '<h2>Our free Android apps and games</h2><ul>' + "".join(f'<li><a href="{e(x["url"])}">{e(x["name"])}</a></li>' for x in own_apps()) + "</ul>"
    (site / "all-pages.html").write_text(prose_page(
        "/all-pages.html", f"All pages | {L.NAME}",
        "A complete list of the shop pages, buying guides, coupons, product notes and visual stories on Going Social Deals.",
        "All pages", "Site map", inner, nav), encoding="utf-8")
    return "all-pages.html"


def catalog_guide(g, products, tag, nav, site=None):
    """Write guides/<slug>.html for one scripts/guide_data.py entry. Returns the page path, or None (too few products)."""
    site = site or SITE
    target = site / "guides" / f"{g['slug']}.html"
    by_asin = {pkey(x): x for x in products}
    picks = [(by_asin[a], name, best, why) for a, name, best, why in g["picks"] if a in by_asin]
    if len(picks) < guide_data.MIN_PICKS:
        if target.exists():
            target.unlink()
        return None
    path = f"/guides/{g['slug']}.html"
    T = GUIDE_TEXT[g.get("lang", "en")]
    crumbs = [(T["home"], "/"), (T["guides"], "/guides.html"), (g["crumb"], None)]
    placement = "guide-" + g["slug"]
    rows = "".join(f'<tr><th scope="row"><a href="#p-{e(pkey(x))}">{e(n)}</a></th><td data-label="{e(T["best"])}">{e(b)}</td>'
                   f'<td data-label="{e(T["why"])}">{e(w)}</td></tr>' for x, n, b, w in picks)
    cards = "".join(f'<div id="p-{e(pkey(x))}">{card(x, tag, placement)}</div>' for x, *_ in picks)
    choose = "".join(f"<li><strong>{e(lead)}</strong> {e(text)}</li>" for lead, text in g["choose"])
    steps = ""
    if g.get("steps"):
        steps = f'<h2>{e(g["steps_h"])}</h2><ol>' + "".join(f"<li>{e(x)}</li>" for x in g["steps"]) + "</ol>"
    fq_html, fq_ld = faq_block(g["faq"], T["faq"])
    updated = content_date(path, [g, [pkey(x) for x, *_ in picks]])
    updated_txt = dt.date.fromisoformat(updated).strftime("%-d %b %Y")
    banner = guide_images.banner_for(g["slug"], g["h1"], g.get("lang", "en"))
    hero = (f'<img class="gs-guide-hero" src="{banner}" width="1200" height="675" alt="{e(g["h1"])}" decoding="async">'
            if banner else "")
    try:  # Google Web Story of this guide (scripts/web_stories.py); never breaks the guide page
        web_stories.write(g, site)
    except Exception as ex:  # noqa: BLE001
        print(f"web story {g['slug']}: skipped ({ex})")
    hero += web_stories.link_html(g, site)
    body = f"""<div class="gs-container">{L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">{T["kicker"]}</p><h1 class="gs-display">{e(g["h1"])}</h1>
    <p>{e(g["intro"])}</p>
    <p class="gs-guide-byline">{T["by"]} · {T["updated"]} <time datetime="{updated}">{updated_txt}</time> · <a href="/how-we-write-guides.html">{T["how"]}</a></p>
    <p class="gs-pagehead__tip">{T["tip"]}</p>{guide_pair_link(g["slug"], site)}{hero}</div>
  <div class="gs-prose" style="max-width:none">
  <h2 id="quick-answer">{T["quick"]}</h2>
  <div class="gs-table-wrap"><table class="gs-table qa-table"><caption>{e(g["caption"])}</caption>
    <thead><tr><th scope="col">{e(g["col"])}</th><th scope="col">{T["best"]}</th><th scope="col">{T["why"]}</th></tr></thead>
    <tbody>{rows}</tbody></table></div>
  <h2>{T["choose"]}</h2>
  <ul>{choose}</ul>
  {steps}
  </div>
  <h2 class="gs-display" style="margin-top:32px">{T["shortlist"]}</h2>
  <div class="pgrid">{cards}</div>
  {fq_html}
  {related_guides(g, site)}
  <p class="gs-note">{e(g["note"])} {T["note"]}</p>
</div>"""
    org = {"@type": "Organization", "name": L.NAME, "url": L.SITE_URL + "/", "publishingPrinciples": L.SITE_URL + "/how-we-write-guides.html"}
    article = {"@context": "https://schema.org", "@type": "Article", "headline": g["h1"], "description": g["desc"],
               "author": org, "publisher": org, "mainEntityOfPage": L.SITE_URL + path,
               "datePublished": g["published"], "inLanguage": T["lang"],
               "dateModified": updated}
    if banner:
        article["image"] = [L.SITE_URL + banner]
    item_list = {"@context": "https://schema.org", "@type": "ItemList", "name": g["caption"], "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "url": L.SITE_URL + ppath(pkey(x))} for i, (x, n, *_) in enumerate(picks, 1)]}
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(L.page(title=f"{g['title']} | {L.NAME}", desc=g["desc"], path=path, body=body, nav=nav, lang=T["lang"],
                             og_image=(L.SITE_URL + banner) if banner else None,
                             active="/guides.html", og_type="article", head_more=guide_alternates(g["slug"], g.get("lang", "en"), site),
                             lds=[L.crumbs_ld(crumbs, path), article, item_list, fq_ld]))
    return path


def catalog_guides(products, tag, nav, site=None):
    """Write every guide in scripts/guide_data.py that has enough listed products. Returns the written paths."""
    written = [p for p in (catalog_guide(g, products, tag, nav, site) for g in guide_data.GUIDES) if p]
    keep = {p.rsplit("/", 1)[-1][:-5] for p in written}
    gone = web_stories.cleanup(site or SITE, keep)
    stories = sorted((site or SITE).joinpath(web_stories.DIR).glob("*.html"))
    print(f"web stories: {len(stories)} live" + (f", removed {len(gone)} old files" if gone else ""))
    return written


# ------------------------------------------------------------------ simple pages

def prose_page(path, title, desc, h1, kicker, inner, nav, robots=None):
    crumbs = [("Home", "/"), (re.sub("<[^>]+>", "", h1).replace("&amp;", "&"), None)]
    body = f"""<div class="gs-container">{L.crumbs(crumbs)}
  <div class="gs-pagehead"><p class="gs-kicker">{e(kicker)}</p><h1 class="gs-display">{h1}</h1></div>
  <div class="gs-prose">{inner}</div></div>"""
    return L.page(title=title, desc=desc, path=path, body=body, nav=nav, active=path, robots=robots, lds=[L.crumbs_ld(crumbs, path)])


# ------------------------------------------------------------------ /ig.html (Instagram link-in-bio landing page)

DEITY_RE = re.compile(r"shiva|mahadev|shankar|krishna|radha|ganesh|ganesha|ganpati|hanuman|lakshmi|laxmi|durga|buddha|"
                      r"ram\b|sai\b|om\b|trishul|nataraja|bal gopal|kanha|murti|idol", re.I)
POOJA_RE = re.compile(r"pooja|puja|agarbatti|incense|dhoop|diya|deepak|mala|rudraksha|camphor|kapur|aarti", re.I)
IG_SECTIONS = [  # first match wins, so each product appears once
    ("shiva", "Shiva paintings", lambda p, t: p["category"] == "Shiva Paintings" or t == "shiva-painting"),
    ("wall-art", "Devotional wall art", lambda p, t: p["category"] == "Deity Paintings"
     or (t in ("painting", "wallart", "frame") and DEITY_RE.search(p["title"]))),
    ("car-idols", "Car dashboard idols", lambda p, t: p["category"] == "Car Dashboard Idols"),
    ("idols", "Idols & statues for home", lambda p, t: t in ("idol", "buddha") or (t == "showpiece" and DEITY_RE.search(p["title"]))),
    # keychains before pooja: "...Rudraksha Damru Keychain" is a keychain, not a mala
    ("keychains", "Spiritual keychains & small gifts", lambda p, t: p["category"] == "Keychains"
     or re.search(r"key ?(chain|ring)", p["title"], re.I)),
    ("pooja", "Pooja & spiritual items", lambda p, t: p["category"] == "Devotional" or t in ("incense", "mala", "candle")
     or POOJA_RE.search(p["title"])),
]
IG_QS = "utm_source=instagram&utm_medium=social&utm_campaign=devotional_products"


def ig_sections(products):
    import product_images as pi
    out, used = [], set()
    for sid, label, match in IG_SECTIONS:
        items = []
        for p in products:
            k = pkey(p)
            if k in used or not image_for(p):
                continue
            if match(p, pi.product_type(p)):
                items.append(p)
                used.add(k)
        if items:
            out.append((sid, label, sorted(items, key=lambda p: RANK.get(pkey(p), 999))))
    return out


def ig_page(products, nav=None):
    """Page behind the Instagram bio link (@bholenath.ki.katha): stand-alone Hindi phone page, see scripts/ig_landing.py.
    Instagram tracking ID, noindex, not in the sitemap. Events: ig_landing_view, ig_category_click, affiliate_outbound_clicked."""
    import ig_landing
    tag = gs.amazon_tag("instagram")
    return ig_landing.render(products, ig_sections(products), formless_rows(products), lambda p: affiliate_url(p, tag))


def editorial_html():
    """How our buying guides and product notes are made (E-E-A-T: who, how, why). Honest about AI-assisted drafting."""
    return """
<p class="pd__lede">Our buying guides answer questions Indian shoppers really search for. Here is exactly how they are made, so you can judge how much to rely on them.</p>
<h2>Who writes them</h2>
<p>Going Social Deals is a small, independent site run from India. We are not a brand or a seller, and brands cannot pay to appear in a guide. See <a href="/about.html">About &amp; how we pick</a> and our <a href="/affiliate-disclosure.html">affiliate disclosure</a>.</p>
<h2>How a guide is made</h2>
<ol>
<li><strong>The topic comes from real searches.</strong> We collect the questions people type into Google in India (from Google's search suggestions), in English and Hindi, and only write a guide when we list at least three products that genuinely fit.</li>
<li><strong>The draft is written with the help of an AI writing tool.</strong> It is given only the facts from each product's own store listing (size, material, wattage, what is in the box) plus general, well-known buying advice.</li>
<li><strong>Every draft passes automatic checks before it is published.</strong> Product facts must come from the listing and are marked "as listed". The draft may not state prices, discounts, ratings, reviews or sales numbers, and may not make medical claims or promise results. Vastu and religious customs are described as traditions, not rules. A draft that fails a check is rewritten once and otherwise not published.</li>
<li><strong>Guides change with the catalogue.</strong> When a product is no longer listed it drops out of the guide automatically. The "Updated" date on a guide changes only when its content actually changes.</li>
</ol>
<h2>What we do not claim</h2>
<ul>
<li>Unless a guide says so, we have <strong>not tested the products ourselves</strong>. Our guides help you decide what to check; the store page shows the full specifications, photos, today's price and buyer feedback.</li>
<li>We do not invent prices, discounts or ratings, and we never show prices that we cannot verify.</li>
</ul>
<h2>Corrections</h2>
<p>If something in a guide is wrong or out of date, tell us on <a href="https://t.me/goingsocial" target="_blank" rel="noopener">Telegram (@goingsocial)</a> or through the <a href="/about.html#contact">contact details on our About page</a>, and we will fix it.</p>
<h2 lang="hi">हम गाइड कैसे लिखते हैं (संक्षेप में)</h2>
<p lang="hi">विषय उन सवालों से आते हैं जो लोग Google पर सच में खोजते हैं। ड्राफ्ट AI टूल की मदद से सिर्फ़ store listing की जानकारी और आम खरीदारी सलाह से बनता है, फिर हर ड्राफ्ट अपने-आप जाँचा जाता है: कोई कीमत, रेटिंग या गारंटी नहीं, और वास्तु को परंपरा के रूप में बताया जाता है। हमने उत्पाद खुद टेस्ट नहीं किए हैं, जब तक गाइड में ऐसा न लिखा हो। गलती दिखे तो Telegram पर बताएं।</p>"""


def about_html():
    return f"""
<p class="pd__lede">Going Social Deals is a small, independent shortlist of useful products from Indian stores, mainly Amazon India. We point you to well-rated, available products and send you to the store to check today’s price. We don’t sell anything ourselves.</p>
<h2 id="how-we-pick">How we pick</h2>
<ol>
  <li><strong>Shortlist.</strong> We look for products people in India actually buy: seasonal and trending searches, store bestseller lists, and everyday needs for home, kitchen, car and devotion.</li>
  <li><strong>Check the listing.</strong> Before a product appears, we open its store listing and keep it only if it is live, available, rated 3.5 stars or higher by buyers on the store, and can be linked with our affiliate tag. Products that fail are not published.</li>
  <li><strong>Re-check.</strong> Listings change, so products are checked again over time and removed when they stop meeting these rules.</li>
  <li><strong>No invented numbers.</strong> We don’t publish prices, discounts or star ratings unless they come from the store’s official data feed with a time stamp. Today the store shows the price; we link you there.</li>
</ol>
<h2>How products are ordered</h2>
<p>Category and search pages are ordered by trend signals (what is seasonal or trending today) and how well buyers rate a product on the store. The daily “Trending” list and the homepage spotlight also give more space to categories that support this site through affiliate links; many electronics do not, so they appear less often there. Brands cannot pay for a place, and every store link is marked as an affiliate link.</p>
<h2>About our images</h2>
<p>Until the store’s official product data is available to us, most product cards show no photo; a few show an openly licensed photo of a similar item, always labelled “Similar item”. Guide images and Pinterest pins use openly licensed photos of the guide’s topic, not of a specific product. Real product photos, specifications and reviews are on the store page.</p>
<h2 id="contact">Contact</h2>
<p>The quickest way to reach us is our Telegram channel, <a href="{L.TELEGRAM}" target="_blank" rel="noopener">@goingsocial</a>. You can also send a short note below.</p>
<form class="gs-form" name="contact" method="POST" action="/about.html?sent=1#contact" data-netlify="true" netlify-honeypot="bot-field">
  <input type="hidden" name="form-name" value="contact">
  <p class="vh"><label>Leave this empty <input name="bot-field"></label></p>
  <label>Message<textarea name="message" required maxlength="2000"></textarea></label>
  <label>Email (optional, only if you want a reply)<input type="email" name="email" autocomplete="email"></label>
  <p class="pd__fine">We only use your message to reply. See our <a href="/privacy.html">privacy policy</a>.</p>
  <button class="gs-btn gs-btn--dark" type="submit">Send message</button>
</form>"""


def disclosure_html():
    return """
<p class="pd__lede">Going Social Deals earns money through affiliate links. Here is exactly what that means.</p>
<h2>Amazon Associates</h2>
<p><strong>As an Amazon Associate we earn from qualifying purchases.</strong> This applies when you tap “Amazon पर देखें” and buy something. Your price is the same.</p>
<h2>Other stores and networks</h2>
<p>Some links (for example to Flipkart or Meesho, when we list them) go through affiliate networks such as EarnKaro, Cuelinks or Wishlink. They work the same way, at no extra cost for you.</p>
<h2>How we mark affiliate links</h2>
<ul><li>Store buttons on this site (“Amazon पर देखें”, “उत्पाद देखें”, “डील देखें”) are affiliate links and are marked <code>rel="sponsored"</code> for search engines.</li>
<li>Posts on our Telegram channel that contain store links are marked <strong>#ad · affiliate link</strong>.</li>
<li>Every page repeats this disclosure in the footer.</li></ul>
<h2>What we don’t do</h2>
<ul><li>We are not the seller. The store sets the price, stock, delivery and returns.</li>
<li>Brands cannot pay to be listed, and we don’t publish invented prices, discounts or ratings.</li>
<li>A click on a store link is not a purchase. The store’s own reports are the only record of what was bought.</li></ul>"""


def terms_html():
    return f"""
<p class="pd__lede">Last updated 29 November 2026. By using this site you agree to these terms.</p>
<h2>What this site is</h2><p>Going Social Deals publishes product recommendations and links to third-party stores. We do not sell products, take payments or handle orders.</p>
<h2>Prices and product information</h2><p>Product details on this site are short summaries we write from the store listing. Prices, availability, specifications, delivery and returns are set by the store and can change at any time; always check the store page before buying.</p>
<h2>Affiliate links</h2><p>Store links are affiliate links. See our <a href="/affiliate-disclosure.html">affiliate disclosure</a>.</p>
<h2>No warranty</h2><p>We check listings carefully but cannot guarantee that every detail is correct or current. Purchases are between you and the store.</p>
<h2>Content and trademarks</h2><p>Our text and illustrations belong to Going Social. Product names, brands and trademarks belong to their owners and are used only to identify products.</p>
<h2>External sites</h2><p>We are not responsible for the content or policies of stores and other sites we link to.</p>
<h2>Changes and contact</h2><p>We may update these terms; the date above shows the latest version. Questions: <a href="{L.TELEGRAM}" target="_blank" rel="noopener">Telegram @goingsocial</a>.</p>"""


def guides_list():
    out = []
    for g in sorted((SITE / "guides").glob("*.html")):
        t = g.read_text(encoding="utf-8")
        m = re.search(r"<h1[^>]*>(.*?)</h1>", t, re.S)
        d = re.search(r'<meta name="description" content="([^"]*)"', t)
        out.append((f"guides/{g.name}", html.unescape(re.sub("<[^>]+>", "", m.group(1))).strip() if m else g.stem,
                    html.unescape(d.group(1)) if d else ""))
    return out


def load_editorial():
    """Our own 'Best for / Why' lines from the guide comparison tables, keyed by ASIN."""
    ed = {}
    for rel, title, _ in guides_list():
        t = (SITE / rel).read_text(encoding="utf-8")
        for m in re.finditer(r'<tr><th scope="row"><a href="#p-([A-Z0-9]{10})">.*?</a></th><td[^>]*>(.*?)</td><td[^>]*>(.*?)</td></tr>', t, re.S):
            ed.setdefault(m.group(1), {"best_for": html.unescape(m.group(2)).strip().rstrip("."),
                                       "why": html.unescape(m.group(3)).strip(), "guide": rel, "guide_title": title})
    return ed


# ------------------------------------------------------------------ analytics/CTA snippets (unchanged contract)

def snippet_for(page_rel, umami):
    """Analytics + (unless excluded) Telegram CTA snippets for one page, each between its own markers."""
    s = "<!-- ANALYTICS:START -->\n"
    if umami:
        s += f'<script defer src="https://cloud.umami.is/script.js" data-website-id="{html.escape(umami)}"></script>\n'
    s += '<script defer src="/track.js"></script>\n<!-- ANALYTICS:END -->\n'
    if str(page_rel) not in CTA_EXCLUDE:
        s += '<!-- TGCTA:START -->\n<script defer src="/cta.js"></script>\n<!-- TGCTA:END -->\n'
    return s


def inject_snippets(site, umami=""):
    """Idempotent: strips old blocks, then adds the current ones before </body>. Returns pages with the CTA."""
    with_cta = []
    for page_file in Path(site).rglob("*.html"):
        text = page_file.read_text(encoding="utf-8")
        if "</body>" not in text or page_file.name.startswith("google") or web_stories.is_amp(text):
            continue  # AMP Web Stories allow no custom scripts
        rel = page_file.relative_to(site).as_posix()
        text = re.sub(r"<!-- ANALYTICS:START -->.*?<!-- ANALYTICS:END -->\n?", "", text, flags=re.S)
        text = re.sub(r"<!-- TGCTA:START -->.*?<!-- TGCTA:END -->\n?", "", text, flags=re.S)
        snip = snippet_for(rel, umami)
        page_file.write_text(text.replace("</body>", snip + "</body>", 1), encoding="utf-8")
        if "TGCTA" in snip:
            with_cta.append(rel)
    return sorted(with_cta)


# ------------------------------------------------------------------ newsletter + push (config-gated)

def newsletter_block(action, lists):
    """Brevo-hosted double opt-in form (docs/growth/snippets/newsletter-signup.html), only for an https action URL."""
    if not action.startswith("https://"):
        return ""
    boxes = "".join(f'<label class="fopt"><input type="checkbox" name="lists[]" value="{e(v)}"><span>{e(k)}</span></label>'
                    for k, v in lists)
    topics = f'<fieldset class="gs-news__topics"><legend>Topics (optional)</legend>{boxes}</fieldset>' if boxes else ""
    return f"""
    <section class="gs-news" aria-labelledby="nl-title">
      <div><h2 id="nl-title" class="gs-display">Get our handpicked finds by email</h2>
        <p>One short email a week with well-rated products we picked. No spam; unsubscribe in one click.</p></div>
      <form class="gs-news__form" method="POST" action="{e(action)}" target="_blank" rel="noopener" data-newsletter>
        <label for="nl-email">Email address</label>
        <div class="gs-news__row"><input id="nl-email" type="email" name="EMAIL" autocomplete="email" required placeholder="you@example.com">
          <button type="submit" class="gs-btn gs-btn--dark">Subscribe</button></div>
        {topics}
        <label class="gs-news__consent"><input type="checkbox" name="OPT_IN" value="1" required>
          <span>I agree to receive the Going Social Deals email. Emails contain affiliate links. See our <a href="/privacy.html">privacy policy</a>.</span></label>
        <input type="text" name="email_address_check" value="" tabindex="-1" autocomplete="off" aria-hidden="true" class="vh">
        <input type="hidden" name="locale" value="en">
        <p class="pd__fine">You’ll get a confirmation email; you’re only subscribed after you click the link in it.</p>
      </form>
    </section>"""


def offer_items(products, camp_pages, now=None, coupons=None, coupon_db=None):
    """Items for the top offer stripe. Never invents a price or a discount:
    - a price appears only for products whose price came from Amazon's API (price_source pa-api/creators-api)
      and was checked in the last 24 h, shown with the check time (Amazon's price-display rule);
    - campaigns only while active (campaigns.py) and with their page built;
    - otherwise evergreen links (trending, Telegram)."""
    now = now or dt.datetime.now()
    out = []
    priced = []
    for p in products:
        if p.get("price_source") not in ("pa-api", "creators-api") or not p.get("price_inr"):
            continue
        try:
            checked = dt.datetime.fromisoformat(str(p.get("price_checked_at") or p.get("price_verified_at")))
        except (TypeError, ValueError):
            continue
        if now - checked <= dt.timedelta(hours=24):
            priced.append((p["price_inr"], p, checked))
    for price, p, checked in sorted(priced, key=lambda x: x[0])[:3]:
        short = re.split(r"[,|(]", p["title"])[0][:48]
        out.append({"tag": f"₹{price:,}", "text": f"{short} (price at {checked:%d %b %H:%M} IST)",
                    "href": f"/p/{p['asin'].lower()}.html"})
    if coupons:  # only LIVE coupons (published, verified, valid); featured first
        top = coupons[0]
        brand = next((b["name"] for b in (coupon_db or {}).get("brands", []) if b.get("slug") == top.get("brand")), top.get("brand", ""))
        out.append({"tag": "Coupon", "text": f"{brand}: {top['title']}", "href": f"/coupons.html#c-{top['id']}"})
    for c, items in camp_pages[:2]:
        out.append({"tag": "Sale picks", "text": f"{c['name']}: {len(items)} products, prices on Amazon", "href": "/" + c["page"]})
    out.append({"tag": "Trending", "text": "Today's 15 trending picks, updated daily", "href": "/trending.html"})
    out.append({"tag": "Telegram", "text": "Get genuine price drops on @goingsocial", "href": "https://t.me/goingsocial"})
    return out


def configure_growth():
    """Newsletter form and web push are rendered only when configured (.env / environment)."""
    action = env("NEWSLETTER_FORM_URL") or env("BREVO_FORM_ACTION_URL")
    lists = [tuple(x.split("=", 1)) for x in env("NEWSLETTER_LISTS").split(",") if "=" in x]  # "Home & kitchen=12,Home decor=13"
    L.GROWTH["newsletter"] = newsletter_block(action, lists)
    app_id = env("ONESIGNAL_APP_ID")
    snip, worker = ROOT / "docs" / "growth" / "snippets" / "push-optin.js", ROOT / "docs" / "growth" / "snippets" / "OneSignalSDKWorker.js"
    push_on = bool(re.fullmatch(r"[0-9a-f-]{36}", app_id or "")) and snip.exists() and worker.exists()
    L.GROWTH["push"] = push_on
    for f, src in ((SITE / "assets" / "push.js", snip), (SITE / "OneSignalSDKWorker.js", worker)):
        if push_on:
            f.write_text(src.read_text().replace('"ONESIGNAL_APP_ID"', json.dumps(app_id)))
        elif f.exists():
            f.unlink()
    return bool(L.GROWTH["newsletter"]), push_on


# ------------------------------------------------------------------ build

NAV = None
OG = {}  # product key -> 1200x630 social card URL (scripts/banners.ensure_og)


def build_nav(products, collections_=()):
    cats = []
    for f, c, _, _, lbl, _ in CATEGORY_PAGES:
        n = sum(1 for p in products if p["category"] in c)
        if n:
            cats.append((lbl, "/" + f, n))
    return {"cats": cats, "total": len(products), "collections": list(collections_)}


def compute_rank(products, pool_keys):
    """Recommended order: today's trending pool first (pool order), then buyer signals (internal only, never shown)."""
    pos = {k: i for i, k in enumerate(pool_keys)}
    ordered = sorted(products, key=lambda p: (pos.get(pkey(p), 10_000), -(p.get("_stars") or 0), -(p.get("_reviews") or 0), p["title"]))
    return {pkey(p): i + 1 for i, p in enumerate(ordered)}


def search_index(products, tag):
    items = []
    for p in sorted(products, key=lambda p: RANK.get(pkey(p), 999)):
        img = image_for(p)
        if not img:
            continue
        vp = verified_price(p)
        it = {"key": pkey(p), "title": p["title"], "brand": brand_of(p), "category": p["category"], "type": type_label(p),
              "blurb": p.get("blurb", ""), "url": ppath(pkey(p)), "buy": affiliate_url(p, tag), "store": store_label(p),
              "img": "" if img.get("kind") == "tile" else img["image_url"], "fb": img.get("fallbacks", []),
              "photo": img.get("kind") in ("photo", "brand"), "rep": img.get("kind") == "representative",
              "rank": RANK.get(pkey(p), 999), "added": ADDED.get(pkey(p), "")}
        if vp:
            it.update(price=vp[0], price_source=vp[1], price_verified_at=vp[2].isoformat(timespec="minutes"))
        items.append(it)
    return {"generated": dt.datetime.now().isoformat(timespec="minutes"), "count": len(items), "items": items}


def main():
    global NAV, RANK, ADDED, DROPS, EDITORIAL
    # Website-specific tracking ID if the owner created one (Associates report then splits
    # website vs Telegram vs Instagram); otherwise the main tag.
    tag = env("AMAZON_TAG_WEB") or env("AMAZON_TRACKING_ID")
    if not tag:
        raise SystemExit("AMAZON_TRACKING_ID missing in .env")
    products = json.loads(DATA.read_text())
    # Products Amazon pays 0% on (fee schedule, e.g. audio under ₹3,000 MRP) are kept out of every listing,
    # like the feed and Telegram already do via gs.eligible_products.
    zero = [p for p in products if p.get("_commission_note")]
    products = [p for p in products if not p.get("_commission_note")]
    if zero:
        print(f"excluded {len(zero)} product(s) with a 0% commission note")
    nl_on, push_on = configure_growth()
    print(f"newsletter form: {'on' if nl_on else 'off (NEWSLETTER_FORM_URL not set)'} | web push: {'on' if push_on else 'off (ONESIGNAL_APP_ID not set)'}")
    # Every listing (category, homepage, trending, campaign pages) shows only products with a valid image.
    import product_images
    products, missing_img, image_map = product_images.resolve_all(products)
    IMAGES.update(image_map)
    print(f"images: {len(products)} products with a verified image, {len(missing_img)} hidden "
          f"(reports/missing-images.md)")
    # 1200x630 social cards (link previews, Google Discover): default brand card + one per product. Incremental.
    import banners
    L.DEFAULT_OG, OG_CARDS = banners.ensure_og(products, SITE, label_of=type_label)
    OG.update(OG_CARDS)
    print(f"og cards: default + {len(OG_CARDS)} products")

    cat_file = ROOT / "data" / "catalog.json"
    catalog = json.loads(cat_file.read_text()) if cat_file.exists() else {}
    for p in products:
        hist = (catalog.get(pkey(p)) or {}).get("history", [])
        first = next((h["at"] for h in hist if h.get("status") == "verified" and h.get("at")), "")
        if first:
            ADDED[pkey(p)] = first[:10]
    drops = json.loads((ROOT / "data" / "price-drops.json").read_text()) if (ROOT / "data" / "price-drops.json").exists() else {}
    DROPS = {k: d for k, d in drops.items() if d.get("new") and d.get("old")}
    EDITORIAL = load_editorial()

    pool = {}
    for back in range(0, 3):  # today's pool, or the latest one from the last 2 days
        pf = ROOT / "data" / "pool" / f"{dt.date.today() - dt.timedelta(days=back)}.json"
        if pf.exists():
            pool = json.loads(pf.read_text())
            break
    by_key = {(p.get("asin") or p.get("url")): p for p in products}
    pool_products = [by_key[i["key"]] for i in pool.get("items", []) if i.get("key") in by_key]
    RANK = compute_rank(products, [pkey(p) for p in pool_products])

    # Under ₹299 (verified prices only). Decided first so collections link it only when indexable.
    import under299
    u_count, u_index, u_rejected = under299.build(products, SITE)
    status = {"date": dt.datetime.now().isoformat(timespec="minutes"), "eligible": u_count, "indexable": u_index,
              "published": u_count > 0, "excluded": under299.summary(u_rejected)}
    (ROOT / "data" / "under-299-status.json").write_text(json.dumps(status, indent=1, ensure_ascii=False) + "\n")
    print(f"under-299.html: {u_count} eligible"
          + (" (indexed)" if u_index else " (noindex, not in sitemap)" if u_count else " (page not written)")
          + f"; excluded: {status['excluded']}")

    # Campaigns (active, enough products) decide collection links before pages are rendered.
    camp_pages = []
    try:
        import campaigns as campaign_engine
        all_camps = campaign_engine.campaigns()
    except Exception as ex:  # never break the site build because of campaign data
        print("campaign pages skipped:", ex)
        all_camps, campaign_engine = [], None
    for c in all_camps:
        if not c.get("page"):
            continue
        items = campaign_engine.products_for(c, products)
        target = SITE / c["page"]
        if c["status"] != "active" or len(items) < c.get("min_products", 4):
            if target.exists():
                target.unlink()
            continue
        camp_pages.append((c, sorted(items, key=lambda p: -campaign_engine.score_offer(p, c))))
    collections_nav = [(c["name"], "/" + c["page"]) for c, _ in camp_pages] + [("Devotional picks", "/devotional.html")]
    global COUPON_RULES
    try:  # coupon platform (data/coupons/, docs/coupons.md): never breaks the product site build
        import coupons_lib
        coupon_db = coupons_lib.load()
        live_coupons = coupons_lib.live_coupons(coupon_db)
        COUPON_RULES = coupons_lib.redirect_rules(coupon_db)
    except Exception as ex:  # noqa: BLE001
        print("coupons skipped:", ex)
        coupon_db, live_coupons, COUPON_RULES = None, [], []
    if live_coupons:
        collections_nav.append(("Coupons & deals", "/coupons.html"))
    NAV = build_nav(products, collections_nav)
    if car_guide(products, tag, NAV):  # written before guides_list()/editorial are read below
        print("guides/car-dashboard-idols.html: written from the live catalogue")
    written = catalog_guides(products, tag, NAV)
    print(f"catalogue guides: {len(written)} written ({', '.join(x.rsplit('/', 1)[-1] for x in written)})")
    EDITORIAL = load_editorial()
    L.OFFERS[:] = offer_items(products, camp_pages, coupons=live_coupons, coupon_db=coupon_db)
    print(f"offer stripe: {len(L.OFFERS)} items")

    pages = ["", "picks.html"]
    total = len(products)
    (SITE / "picks.html").write_text(listing_page(
        products, tag, path="/picks.html", title=f"Hand-checked Amazon India picks | {L.NAME}",
        desc=f"Browse all {total} hand-checked picks for home, kitchen, gadgets, grooming, car and devotion. Filter by category, type and brand.",
        h1='All <em>picks</em>', lede="Every product we currently list. Filter by category, type or brand, or search within the list.",
        crumb="All picks", nav=NAV, kicker="Shop", placement="picks"))
    print(f"picks.html: {total} products")

    for fname, cats, title, h1, lbl, intro in CATEGORY_PAGES:
        items = [p for p in products if p["category"] in cats]
        target = SITE / fname
        if not items:
            if target.exists():
                target.unlink()
            continue
        types = [t for t, _ in collections.Counter(type_label(p) for p in items).most_common(3)]
        type_txt = ", ".join(plural(t) for t in types[:-1]) + (" and " if len(types) > 1 else "") + plural(types[-1])
        type_txt = type_txt[0].upper() + type_txt[1:]
        desc = f"{type_txt}: {len(items)} hand-checked {'pick' if len(items) == 1 else 'picks'} from Amazon India. Compare and see today’s price on the store."
        real = [plural(x) for x in types if x != "Product"][:2]
        dyn = f"{lbl}: {' & '.join(real)}" if real else title
        if len(dyn) > 39 and len(real) > 1:  # keep "<dyn> | Going Social Deals" <= 60 chars
            dyn = f"{lbl}: {real[0]} & more"
        dyn = CATEGORY_SEO_TITLE.get(fname, dyn)  # what people search (data/seo/keyword-map.json), not our internal labels
        desc = CATEGORY_SEO_DESC.get(fname, desc)
        fq_html, fq_ld = category_faq(fname)
        target.write_text(listing_page(items, tag, path="/" + fname, title=f"{dyn} | {L.NAME}", desc=desc, h1=h1, extra=category_extra(fname),
                                       faq_html=fq_html, faq_ld=fq_ld, body_attrs=f' data-view-category="{e(fname[:-5])}"',
                                       lede=f"{intro} Most popular here: {type_txt[0].lower() + type_txt[1:]}. {len(items)} {'pick' if len(items) == 1 else 'picks'}, checked on the store.",
                                       crumb=lbl, nav=NAV, kicker="Category", placement="category",
                                       top=formless_featured(products, tag) if fname in FORMLESS_PAGES else ""))
        pages.append(fname)
        print(f"{fname}: {len(items)} products")
    for hp in HINDI_CATEGORY_PAGES:  # Hindi landing pages (same products as the English category)
        items = [p for p in products if p["category"] in hp["cats"]]
        target = SITE / hp["file"]
        if len(items) < 3:
            if target.exists():
                target.unlink()
            continue
        fq_html, fq_ld = faq_block(hp["faq"], "अक्सर पूछे जाने वाले सवाल")
        hi_guides = [x for x in guide_data.GUIDES if x.get("lang") == "hi" and hp["en"] in x.get("link_from", [])
                     and (SITE / "guides" / f"{x['slug']}.html").exists()]
        extra = ('<p class="gs-pagehead__guides">पहले पढ़ें: ' + " · ".join(f'<a href="/guides/{e(x["slug"])}.html">{e(x["crumb"])}</a>' for x in hi_guides)
                 + "</p>" if hi_guides else "") + f'<p class="gs-pagehead__guides"><a href="/{hp["en"]}" hreflang="en" lang="en">View this category in English →</a></p>'
        target.write_text(listing_page(items, tag, path="/" + hp["file"], title=f'{hp["title"]} | {L.NAME}', desc=hp["desc"], h1=e(hp["h1"]),
                                       lede=hp["lede"], crumb=hp["crumb"], nav=NAV, kicker="हिंदी", placement="category-hi", extra=extra,
                                       faq_html=fq_html, faq_ld=fq_ld, lang="hi-IN", home="होम", related=False,
                                       note="कीमत और स्टॉक store पेज पर दिखते हैं और बदलते रहते हैं। आज की कीमत के लिए “Amazon पर देखें” दबाएं। हम विक्रेता नहीं हैं।",
                                       body_attrs=f' data-view-category="{e(hp["file"][:-5])}"',
                                       top=formless_featured(products, tag) if hp["file"] in FORMLESS_PAGES else ""))
        pages.append(hp["file"])
        print(f"{hp['file']}: {len(items)} products (Hindi)")
    hindi_hub(NAV)  # after the Hindi category pages, so the hub lists them

    for c, items in camp_pages:
        sale, ev = c.get("sale") or {}, c.get("event") or {}
        if sale:
            how = {"confirmed": "as announced", "reported": "dates as reported in the news"}.get(sale["confidence"], sale["confidence"])
            when = (f"The {sale['name']} is on (from {sale.get('start')}"
                    + (f" to {sale['end']}" if sale.get("end") else ", end date not announced") + f"; {how}). ")
        elif ev:
            when = f"{ev['name']} is on {ev['date']}. "
        else:
            when = ""
        lede = (when + "These are our well-rated picks for it. Prices and any sale offers are shown on the store page; "
                "tap to check today's price.")
        (SITE / c["page"]).write_text(listing_page(
            items, campaign_engine.campaign_tag(c), path="/" + c["page"], title=f"{c['name']}: our picks | {L.NAME}",
            desc=f"{c['name']}: {len(items)} hand-picked, well-rated products from Amazon India. Sale prices are shown on the store page.",
            h1=html.escape(c["name"]), lede=lede, crumb=c["name"], nav=NAV, kicker="Collection", placement="campaign"))
        pages.append(c["page"])
        print(f"{c['page']}: {len(items)} products (campaign {c['id']})")

    if pool_products:
        (SITE / "trending.html").write_text(listing_page(
            pool_products, tag, path="/trending.html", title=f"Trending today: {len(pool_products)} hand-picked finds | {L.NAME}",
            desc="Today's hand-picked list of well-rated products people are shopping for in India: seasonal, trending and evergreen picks, refreshed daily.",
            h1='Trending <em>today</em>', lede=f"Today’s list (updated {pool.get('date', '')}): trending, seasonal and evergreen favourites.",
            crumb="Trending today", nav=NAV, kicker="Updated daily", placement="trending"))
        pages.append("trending.html")
        print(f"trending.html: {len(pool_products)} products")

    # Homepage: editor's picks (higher-commission categories, max 2 per category, price drops first),
    # trending rail and "more picks", with no product repeated across sections.
    priority = DEVOTIONAL + ["Home Decor", "Gifts & Decor", "Beauty", "Fashion", "Car Accessories",
                             "Home & Kitchen", "Personal Care"]
    ranked = sorted((p for p in products if p["category"] in priority),
                    key=lambda p: (-(p.get("_stars") or 0), priority.index(p["category"])))
    featured, per_cat = [], {}
    for p in ranked:
        if per_cat.get(p["category"], 0) < 2:
            featured.append(p)
            per_cat[p["category"]] = per_cat.get(p["category"], 0) + 1
        if len(featured) == 6:
            break
    img_rank = {"photo": 0, "brand": 0, "representative": 1}
    featured = sorted(featured, key=lambda p: (img_rank.get((image_for(p) or {}).get("kind"), 2), p.get("asin") not in DROPS))[:5]
    used = {pkey(p) for p in featured}
    trending = [p for p in pool_products if pkey(p) not in used][:10]
    used |= {pkey(p) for p in trending}
    more = [p for p in sorted(products, key=lambda p: RANK.get(pkey(p), 999)) if pkey(p) not in used][:8]
    cat_tiles = []
    for f, cats, _, _, lbl, _ in CATEGORY_PAGES:
        items = sorted((p for p in products if p["category"] in cats), key=lambda p: RANK.get(pkey(p), 999))
        if items and (SITE / f).exists():
            types = [t for t, _ in collections.Counter(type_label(p) for p in items).most_common(2)]
            cat_tiles.append((f, lbl, len(items), image_for(items[0])["image_url"], [plural(t) for t in types]))
    colls = [("Collection", c["name"], f"{len(items)} picks for the sale; prices on the store", "/" + c["page"]) for c, items in camp_pages]
    colls += [("Guide", t, d[:110] + ("…" if len(d) > 110 else ""), "/" + r) for r, t, d in guides_list()]
    colls += [("Tool", "Bank offer calculator", "Work out your real price after a card discount.", "/bank-offer-calculator.html"),
              ("Guide", "How to spot a fake discount", "How inflated MRPs work during sales, and how to check.", "/fake-discount-guide.html")]
    if u_index:
        colls.insert(0, ("Budget", "Under ₹299", "Small finds with prices we verified.", "/under-299.html"))
    (SITE / "index.html").write_text(home_page(products, featured, trending, more, colls, tag, NAV, cat_tiles))
    print(f"index.html: {len(featured)} editor's picks, {len(trending)} trending, {len(more)} more")

    # Product detail pages (one per shown product); stale ones removed.
    pdir = SITE / "p"
    pdir.mkdir(exist_ok=True)
    PAGE_TITLES.update(unique_short_titles(products))
    keep = set()
    for p in products:
        same_type = [r for r in products if r is not p and type_label(r) == type_label(p)]
        same_cat = [r for r in products if r is not p and r["category"] == p["category"] and r not in same_type]
        related = sorted(same_type, key=lambda r: RANK.get(pkey(r), 999)) + sorted(same_cat, key=lambda r: RANK.get(pkey(r), 999))
        name = ppath(pkey(p)).rsplit("/", 1)[1]
        keep.add(name)
        old = [f for f in pdir.glob("*.html") if f.name.lower() == name and f.name != name]
        for f in old:  # pre-lowercase page (B0XXXX.html): remove first so case-insensitive disks really rename it
            f.unlink()
        (pdir / name).write_text(detail_page(p, tag, related[:8], NAV))
    for f in pdir.glob("*.html"):
        if f.name not in keep:
            f.unlink()
    indexed_products = [ppath(pkey(p)).lstrip("/") for p in products if product_indexable(p)]
    print(f"p/: {len(keep)} product pages ({len(indexed_products)} indexable with a product note, the rest noindex,follow)")

    # Search results, saved list, hubs and trust pages.
    (SITE / "search.html").write_text(listing_page(
        products, tag, path="/search.html", title=f"Search | {L.NAME}", desc="Search every product we list by name, brand, type or category, then filter and sort the results.",
        h1="Search", lede="Type in the box to search all products. Filters and sorting work with your search.",
        crumb="Search", nav=NAV, robots="noindex, follow", kicker="Find", placement="search", related=False))
    saved_body = f"""<div class="gs-container">{L.crumbs([("Home", "/"), ("Saved", None)])}
  <div class="gs-pagehead"><p class="gs-kicker">Your list</p><h1 class="gs-display">Saved products</h1>
    <p>Saved only in this browser on this device. Nothing is sent to us.</p></div>
  <div data-saved-page><div class="toolbar"><p class="toolbar__count">Tap ♡ on any product to save it here.</p>
    <button class="gs-btn gs-btn--outline gs-btn--sm" type="button" data-saved-clear hidden>Clear saved list</button></div>
    <div class="pgrid" hidden></div>
    <div class="empty" data-empty>{L.I['heart']}<h2>Nothing saved yet</h2><p>Tap the heart on a product to keep it here for later.</p><a class="gs-btn gs-btn--dark" href="/picks.html">Browse all picks</a></div></div>
</div>"""
    (SITE / "saved.html").write_text(L.page(title=f"Saved products | {L.NAME}", desc="Products you saved with the heart button. Your list stays in this browser on this device and is never sent to us.",
                                            path="/saved.html", body=saved_body, nav=NAV, active="/saved.html", robots="noindex, follow"))
    gl = guides_list()
    hub = "".join(f'<a class="coll" href="/{e(r)}" data-collection="{e(r)}"><small>Guide</small><b>{e(t)}</b><span>{e(d)}</span></a>' for r, t, d in gl)
    if (SITE / "hindi-guides.html").exists():
        hub = ('<a class="coll" href="/hindi-guides.html" lang="hi"><small>हिंदी</small><b>सब हिंदी गाइड</b>'
               '<span>घर, पूजा, रसोई और गाड़ी के सामान के लिए आसान हिंदी में खरीदारी गाइड।</span></a>') + hub
    hub += ('<a class="coll" href="/bank-offer-calculator.html" data-collection="calculator"><small>Tool</small><b>Bank offer calculator</b><span>Work out your real price after a card discount, with minimum spend and caps.</span></a>'
            '<a class="coll" href="/fake-discount-guide.html" data-collection="fake-discounts"><small>Guide</small><b>How to spot a fake discount</b><span>How inflated MRPs work during sales, and how to check a deal.</span></a>')
    (SITE / "guides.html").write_text(prose_page(
        "/guides.html", f"Buying guides & tools | {L.NAME}",
        "Short, practical buying guides and tools: Shiva paintings, Buddha statues, kitchen appliances, home decor, gifts, bank offers and fake discounts.",
        "Guides &amp; tools", "Before you buy", f'<div class="coll-grid" style="max-width:none">{hub}</div>', NAV).replace('class="gs-prose"', 'class="gs-prose" style="max-width:none"'))
    (SITE / "how-we-write-guides.html").write_text(prose_page(
        "/how-we-write-guides.html", f"How we write our buying guides | {L.NAME}",
        "Where our guide topics come from, how drafts are written with an AI tool from listing facts, the checks every guide passes, and what we do not claim.",
        "How we write our buying guides", "Editorial policy", editorial_html(), NAV))
    (SITE / "about.html").write_text(prose_page("/about.html", f"About us and how we pick products | {L.NAME}",
                                                "Who runs Going Social Deals, how products are checked before they are listed, how they are ordered, and how to contact us.",
                                                "About &amp; how we pick", "About", about_html(), NAV))
    (SITE / "affiliate-disclosure.html").write_text(prose_page("/affiliate-disclosure.html", f"Affiliate disclosure | {L.NAME}",
                                                               "How Going Social Deals earns money: Amazon Associates and other affiliate networks, how links are marked, and what we never do.",
                                                               "Affiliate disclosure", "Transparency", disclosure_html(), NAV))
    (SITE / "terms.html").write_text(prose_page("/terms.html", f"Terms of use | {L.NAME}",
                                                "Terms for using Going Social Deals: we link to stores and do not sell products; prices and availability are set by the store.",
                                                "Terms of use", "Legal", terms_html(), NAV))
    # 404 page: Netlify serves /404.html with HTTP status 404 for any missing path (verified: live returns 404).
    # noindex and never in the sitemap; it points visitors back to search, categories and guides.
    nf_links = "".join(f'<a class="gs-quick-a" href="/{f}">{e(lbl)}</a>' for f, cats, _, _, lbl, _ in CATEGORY_PAGES if (SITE / f).exists())
    (SITE / "404.html").write_text(prose_page(
        "/404.html", f"Page not found | {L.NAME}", "This page does not exist or has moved. Search our picks or browse a category.",
        "Page not found", "404",
        f'<p>This page does not exist or has moved. Try a search, or browse a category.</p>{L.search_form("listing", "Search products or brands", prefill=False)}'
        f'<div class="gs-quick" style="margin-top:16px">{nf_links}<a class="gs-quick-a" href="/picks.html">All picks</a><a class="gs-quick-a" href="/guides.html">Guides</a></div>',
        NAV, robots="noindex, follow"))
    if coupon_db is not None:
        try:
            import coupon_pages
            cp = coupon_pages.build(SITE, NAV, coupon_db)
            pages += cp
            print(f"coupons: {len(live_coupons)} live; {len(cp)} indexable coupon page(s)")
        except Exception as ex:  # noqa: BLE001
            print("coupon pages skipped:", ex)
    # Instagram link-in-bio landing page: campaign page (noindex, never in the sitemap).
    (SITE / "ig.html").write_text(ig_page(products, NAV))
    (SITE / "image-credits.html").write_text(image_credits_page(products, NAV))
    print(f"ig.html: {sum(len(i) for _, _, i in ig_sections(products))} devotional products (tag {gs.amazon_tag('instagram')})")
    pages += ["guides.html", "about.html", "how-we-write-guides.html", "affiliate-disclosure.html", "terms.html", "privacy.html"]
    for extra in ["bank-offer-calculator.html", "fake-discount-guide.html"]:
        if (SITE / extra).exists():
            pages.append(extra)
    pages += sorted(f"guides/{g.name}" for g in (SITE / "guides").glob("*.html"))
    pages += sorted(f"{web_stories.DIR}/{s.name}" for s in (SITE / web_stories.DIR).glob("*.html"))  # Google: list stories
    pages += sorted(indexed_products)  # product pages with a product note
    if (SITE / "hindi-guides.html").exists():
        pages.append("hindi-guides.html")
    pages.append(all_pages_hub(pages, NAV))

    (SITE / "search-index.json").write_text(json.dumps(search_index(products, tag), ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"search-index.json: {len(products)} products")

    # Product images on hand-written pages (guides): same resolver as the generated cards.
    static = product_images.inject_static(SITE, IMAGES, json.loads(DATA.read_text()))
    if static:
        print("images on guide pages:", ", ".join(f"{k} {v}" for k, v in sorted(static.items())))
    # Card offers: only verified, unexpired offers from data/bank-offers.json reach the calculator page.
    import bank_offers
    shown = bank_offers.inject(SITE)
    if shown is not None:
        print(f"bank-offer-calculator.html: {shown} verified card offers shown")
    # Shared head/header/footer on every page (generated pages already have them; hand-written ones get them).
    print(f"layout: {len(L.inject_layout(SITE, NAV))} pages")
    # Measurement + the sticky Telegram CTA, between markers (idempotent); CTA skipped on CTA_EXCLUDE pages.
    cta_pages = inject_snippets(SITE, env("ANALYTICS_UMAMI_WEBSITE_ID"))
    print(f"telegram CTA on {len(cta_pages)} pages (excluded: {', '.join(sorted(CTA_EXCLUDE))})")
    # Google Analytics 4 / Tag Manager with Consent Mode v2 — only when GA4_MEASUREMENT_ID / GTM_CONTAINER_ID are set.
    import analytics_tags
    gcfg = analytics_tags.config(env)
    n_g = analytics_tags.inject(SITE, gcfg)
    print("google tags:", f"{n_g} pages ({'GA4 ' + gcfg['ga'] if gcfg['ga'] else ''}{' GTM ' + gcfg['gtm'] if gcfg['gtm'] else ''},"
          f" consent default denied)" if gcfg else "off (no GA4/GTM id)")
    # SEO agent overrides (data/seo/overrides.json): titles/descriptions/alt text, applied last and idempotently.
    import seo_overrides
    ov = seo_overrides.apply(SITE)
    if ov:
        print(f"seo overrides: {len(ov)} pages")

    if u_index:
        pages.append("under-299.html")
    base = L.SITE_URL + "/"
    def lastmod(p):
        f = SITE / (p or "index.html")
        try:
            t = f.read_text(encoding="utf-8")
        except OSError:
            return ""
        return f"<lastmod>{content_date('page:/' + p, lastmod_payload(p, t))}</lastmod>"
    def image_tag(p):  # guide banners -> Google Images (image sitemap extension)
        try:
            m = re.search(r'class="gs-guide-hero" src="([^"]+)"', (SITE / (p or "index.html")).read_text(encoding="utf-8"))
        except OSError:
            return ""
        return f"<image:image><image:loc>{L.SITE_URL}{m.group(1)}</image:loc></image:image>" if m else ""
    # Only indexable pages in the sitemap (2 Dec 2026: Search Console showed 24 noindex product pages listed there,
    # a mixed signal that wastes crawls on a new site). The final file decides, after overrides ran.
    pages = [p for p in dict.fromkeys(pages) if sitemap_ok(SITE / (p or "index.html"))]
    urls = "".join(f"  <url><loc>{base}{p}</loc>{lastmod(p)}{image_tag(p)}</url>\n" for p in pages)
    apps_sitemap()
    (SITE / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
        f'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">\n{urls}</urlset>\n')
    (SITE / "llms.txt").write_text(llms_txt(pages), encoding="utf-8")
    (SITE / "llms-full.txt").write_text(llms_full_txt(pages), encoding="utf-8")
    # Search + AI-answer crawlers named explicitly (ChatGPT search = OAI-SearchBot/Bing, Perplexity, Claude, Gemini,
    # Copilot = Bing): everything public is allowed; the private dashboard path is never linked or listed.
    ai_bots = ["OAI-SearchBot", "ChatGPT-User", "GPTBot", "PerplexityBot", "Perplexity-User", "ClaudeBot", "Claude-SearchBot",
               "Google-Extended", "Bingbot", "Applebot", "Applebot-Extended", "DuckDuckBot"]
    (SITE / "robots.txt").write_text("User-agent: *\nAllow: /\n\n" + "".join(f"User-agent: {b}\n" for b in ai_bots)
                                     + f"Allow: /\n\nSitemap: {base}sitemap.xml\nSitemap: {base}apps-sitemap.xml\nSitemap: {base}cinevia-sitemap.xml\n")
    print("sitemap.xml:", len(dict.fromkeys(pages)), "urls")
    print("_redirects:", write_redirects(SITE, extra=COUPON_RULES), "aliases -> .html,", len(COUPON_RULES), "coupon /go/ rules")
    print("web tracking ID on hand-written pages:", web_tag_pages(SITE), "page(s) updated")
    try:  # private, encrypted owner dashboard (scripts/admin_dashboard.py); never breaks the build
        import admin_dashboard
        print(admin_dashboard.write(SITE))
    except Exception as ex:  # noqa: BLE001
        print("admin dashboard skipped:", str(ex)[:160])


def web_tag_pages(site=SITE, main=None, web=None):
    """Website links use the website tracking ID (AMAZON_TAG_WEB) so Amazon reports clicks/orders per channel.
    Hand-written pages (guides, tools) were written with the main Store ID; switch only our own amazon.in links
    from the main ID to the web ID. No-op when no web ID is configured. Returns the number of pages changed."""
    main = main or env("AMAZON_TRACKING_ID")
    web = web or env("AMAZON_TAG_WEB")
    if not main or not web or main == web:
        return 0
    pat = re.compile(r'(https://(?:www\.)?amazon\.in/[^"\'\s<>]*?[?&]tag=)' + re.escape(main) + r'(?=[&"\'\s<>]|$)')
    changed = 0
    for f in sorted(Path(site).rglob("*.html")):
        text = f.read_text(encoding="utf-8")
        new_text = pat.sub(lambda m: m.group(1) + web, text)
        if new_text != text:
            f.write_text(new_text, encoding="utf-8")
            changed += 1
    return changed


REDIRECT_SKIP = {"index.html", "404.html"}
COUPON_RULES = []


def write_redirects(site=SITE, extra=None):
    """One permanent redirect per real page from its extensionless alias to the canonical .html URL
    (/about -> /about.html, /guides/x -> /guides/x.html, /p/b0x -> /p/b0x.html). Forced ('!') because Netlify
    otherwise serves about.html for /about with HTTP 200 (duplicate URL). A request for the .html URL itself never
    matches a rule, so no loop is possible. Only pages that exist get a rule; nothing else is redirected."""
    rules = []
    for folder, prefix in ((site, "/"), (site / "guides", "/guides/"), (site / "p", "/p/"), (site / "coupons", "/coupons/")):
        for f in sorted(folder.glob("*.html")) if folder.exists() else []:
            if f.name in REDIRECT_SKIP or f.name.startswith("google"):
                continue
            rules.append(f"{prefix}{f.stem} {prefix}{f.name} 301!")
    extra = list(extra or [])
    (site / "_redirects").write_text("# generated by scripts/build_site.py: extensionless aliases -> canonical .html\n"
                                     + "\n".join(rules) + "\n"
                                     + ("# coupon affiliate redirects (coupons_lib.redirect_rules; destinations only from our data)\n"
                                        + "\n".join(extra) + "\n" if extra else ""))
    return len(rules)


if __name__ == "__main__":
    main()
