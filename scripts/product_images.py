#!/usr/bin/env python3
"""Product image resolver: one image for every product card on every page.

Order of sources (first valid one wins), recorded per ASIN in data/product-images.json:
  0. owner   - the owner's own photo of the exact product, cleaned + stored locally (scripts/image_library.py:
               owner-photos/<ASIN>.jpg -> `owner-import`, or video_assets.py add) -> exact
  1b. creators-api cache - Amazon image URL from the official API, max 24 h old (scripts/amazon_creators.py), served
               from Amazon's URL, never stored as a file -> exact
  4. representative - a licensed (CC0/PDM/CC BY) similar-item photo found automatically via Openverse and stored
               locally with attribution (scripts/image_library.py); always labelled "Similar item" -> NOT exact
  Every product without any of these gets the compact theme-aware "Photo on <store>" panel (HTML, not an image).
  1. photo   - the product's own image_url from an authorized source (Amazon Creators API / PA-API,
               an affiliate network feed, or the owner's own photo). Amazon photos may ONLY come from
               Amazon's API; we never scrape, download or hot-link Amazon images.
  2. creators-api - Amazon Creators API GetItems (images.primary.large). NOT_CONFIGURED until the
               Associates account qualifies (~10 qualifying sales in 30 days) and credentials are in .env.
  3. tile    - our own product-type artwork, generated here: deals-site/img/p/<ASIN>.svg. It shows
               what the product is (smart watch, kettle, Buddha statue, ...) and says "photos on store";
               never a photo of a different product. Matched by ASIN (embedded as data-asin).
  Last-resort browser fallback on load errors: the ASIN-matched Pinterest pin (deals-site/pins/p/<ASIN>.png).
A product with no valid image is not rendered and is listed in reports/missing-images.md.

Run:  python3 scripts/product_images.py            # resolve all, write tiles + mapping + report
"""
import datetime as dt
import hashlib
import html
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "deals-site"
MAP = ROOT / "data" / "product-images.json"
REPORT = ROOT / "reports" / "missing-images.md"
TILE_DIR = SITE / "img" / "p"
PIN_DIR = SITE / "pins" / "p"
TILE_VERSION = 5  # 5: honest "photo not available" panel (no product artwork); 2-4 were type illustrations
PHOTO_SOURCES = {"pa-api", "creators-api", "network-feed", "owner", "brand_official"}
REP_LABEL = "Similar item"
BRAND_IMAGES = ROOT / "data" / "brand-images.json"  # owner-curated: {asin: {image_url, source_page, license_note}}
TILE_NOTE = "See the actual product photos on Amazon"
PHOTO_HOSTS = {"m.media-amazon.com", "images-na.ssl-images-amazon.com", "images-eu.ssl-images-amazon.com",
               "rukminim1.flixcart.com", "rukminim2.flixcart.com", "images.meesho.com"}
ASIN_RE = re.compile(r"^[A-Z0-9]{10}$")
W, H = 800, 500

# ------------------------------------------------------------------ product type -> artwork

S = 'fill="none" stroke="#fff" stroke-width="9" stroke-linecap="round" stroke-linejoin="round"'
F = 'fill="#fff"'
FS = 'fill="#fff" fill-opacity=".22"'
ICONS = {
    "watch": f'<rect x="-36" y="-125" width="72" height="62" rx="12" {S}/><rect x="-36" y="63" width="72" height="62" rx="12" {S}/>'
             f'<rect x="-62" y="-70" width="124" height="140" rx="30" {S}/><rect x="-44" y="-52" width="88" height="104" rx="16" {FS}/>'
             f'<path d="M0 0V-28M0 0L20 12M66 -14H76" {S}/>',
    "powerbank": f'<rect x="-55" y="-112" width="110" height="224" rx="24" {S}/>'
                 f'<path d="M10 -58L-24 6H2L-10 56L24 -8H-2Z" {F}/><circle cx="-18" cy="86" r="6" {F}/><circle cx="0" cy="86" r="6" {F}/><circle cx="18" cy="86" r="6" {F}/>',
    "speaker": f'<rect x="-125" y="-66" width="250" height="132" rx="66" {S}/><circle cx="-52" cy="0" r="38" {S}/><circle cx="52" cy="0" r="38" {S}/>'
               f'<circle cx="-52" cy="0" r="12" {F}/><circle cx="52" cy="0" r="12" {F}/>',
    "keyboard": f'<rect x="-135" y="-40" width="190" height="100" rx="14" {S}/>'
                + "".join(f'<rect x="{-115 + 30 * i}" y="{-22 + 28 * j}" width="18" height="14" rx="3" {F}/>' for i in range(5) for j in range(2))
                + f'<rect x="-95" y="34" width="110" height="12" rx="4" {F}/><rect x="80" y="-20" width="54" height="84" rx="27" {S}/><path d="M107 -20V8" {S}/>',
    "cable": f'<path d="M-95 70C-95 -40 95 40 95 -70" {S}/><rect x="-112" y="62" width="34" height="56" rx="8" {S}/><rect x="78" y="-118" width="34" height="56" rx="8" {S}/>'
             f'<path d="M-102 118V132M-88 118V132M88 -118V-132M102 -118V-132" {S}/>',
    "kettle": f'<path d="M-70 100L-56 -38Q-50 -70 -18 -74H22Q54 -70 58 -38L74 100Z" {S}/><path d="M-58 -16L-104 -52L-96 -26L-62 12" {S}/>'
              f'<path d="M60 -48Q118 -40 114 36Q110 70 74 74" {S}/><rect x="-16" y="-96" width="32" height="22" rx="7" {S}/><path d="M-90 112H92" {S}/>',
    "mixer": f'<path d="M-56 -112H56L40 36H-40Z" {S}/><path d="M-66 -112H66" {S}/><path d="M-26 -60H26M-20 -24H20" {S}/>'
             f'<rect x="-72" y="40" width="144" height="76" rx="18" {S}/><circle cx="0" cy="78" r="14" {F}/>',
    "bulb": f'<path d="M-38 42Q-38 12 -56 -6A72 72 0 1 1 56 -6Q38 12 38 42Z" {S}/><path d="M-34 64H34M-28 86H28M-14 108H14" {S}/><path d="M-20 0L0 -26L20 0" {S}/>',
    "container": f'<rect x="-120" y="-50" width="150" height="150" rx="22" {S}/><rect x="-130" y="-84" width="170" height="34" rx="10" {S}/>'
                 f'<rect x="56" y="8" width="80" height="92" rx="14" {S}/><rect x="50" y="-16" width="92" height="24" rx="8" {S}/><path d="M-90 10H0M-90 40H-20" {S}/>',
    "chopper": f'<path d="M-82 -20H82L66 100H-66Z" {S}/><rect x="-92" y="-52" width="184" height="32" rx="10" {S}/><path d="M0 -52V-92" {S}/>'
               f'<circle cx="0" cy="-104" r="13" {S}/><path d="M-42 40Q0 18 42 40M-42 64Q0 86 42 64" {S}/>',
    "tiffin": f'<rect x="-72" y="-58" width="144" height="46" rx="12" {S}/><rect x="-72" y="-6" width="144" height="46" rx="12" {S}/>'
              f'<rect x="-72" y="46" width="144" height="46" rx="12" {S}/><path d="M-84 -40V-112H84V-40M-84 -40V80M84 -40V80" {S}/>',
    "trimmer": f'<rect x="-32" y="-88" width="64" height="196" rx="30" {S}/><rect x="-40" y="-122" width="80" height="34" rx="8" {S}/>'
               f'<path d="M-28 -136V-122M-12 -136V-122M4 -136V-122M20 -136V-122" {S}/><circle cx="0" cy="-30" r="11" {F}/><path d="M0 18V48" {S}/>',
    "hairdryer": f'<path d="M-104 -62H38Q92 -62 92 -16Q92 30 38 30H-104Z" {S}/><rect x="-136" y="-52" width="32" height="72" rx="8" {S}/>'
                 f'<path d="M-6 30L-22 122H22L36 30" {S}/><circle cx="38" cy="-16" r="22" {S}/>',
    "buddha": f'<circle cx="0" cy="-78" r="50" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="6"/><circle cx="0" cy="-80" r="25" {F}/>'
              f'<circle cx="0" cy="-108" r="10" {F}/><path d="M-30 -50Q0 -62 30 -50L48 22Q72 32 86 60Q92 88 60 92H-60Q-92 88 -86 60Q-72 32 -48 22Z" {F}/>'
              f'<ellipse cx="0" cy="44" rx="26" ry="10" fill="#000" fill-opacity=".18"/>',
    "clock": f'<circle cx="0" cy="0" r="104" {S}/><path d="M0 0V-62M0 0L46 26" {S}/><circle cx="0" cy="0" r="9" {F}/>'
             f'<path d="M0 -88V-76M88 0H76M0 88V76M-88 0H-76" {S}/>',
    "shelves": f'<path d="M-124 -56H40M-40 14H124M-124 84H40" stroke="#fff" stroke-width="14" stroke-linecap="round"/>'
               f'<rect x="-96" y="-98" width="26" height="38" rx="6" {S}/><path d="M60 -30V8M76 -38V8M92 -26V8" {S}/>'
               f'<circle cx="-60" cy="58" r="20" {S}/><path d="M-60 38V22" {S}/>',
    "moonlamp": f'<circle cx="0" cy="-22" r="88" {F} fill-opacity=".92"/><circle cx="-30" cy="-50" r="16" fill="#000" fill-opacity=".12"/>'
                f'<circle cx="28" cy="-4" r="22" fill="#000" fill-opacity=".1"/><circle cx="20" cy="-62" r="9" fill="#000" fill-opacity=".12"/>'
                f'<path d="M0 66V100M-48 104H48" {S}/>',
    "painting": f'<rect x="-124" y="-94" width="248" height="188" rx="8" {S}/><rect x="-102" y="-72" width="204" height="144" rx="2" {FS}/>'
                f'<path d="M-100 70L-40 2L0 40L42 -20L100 70" {S}/><circle cx="58" cy="-40" r="16" {F}/>',
    "shiva-painting": f'<rect x="-124" y="-104" width="248" height="208" rx="8" {S}/><rect x="-102" y="-82" width="204" height="164" rx="2" {FS}/>'
                      f'<path d="M0 -66V66M-40 -56Q-40 -14 0 -10Q40 -14 40 -56M0 -66L-10 -48M0 -66L10 -48" {S}/>'
                      f'<path d="M-16 20L16 20L-16 48L16 48Z" {F}/>',
    "idol": f'<circle cx="0" cy="-52" r="46" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="6"/><circle cx="0" cy="-52" r="25" {F}/>'
            f'<path d="M-18 -74L0 -102L18 -74Z" {F}/><path d="M-44 64Q-48 -12 0 -22Q48 -12 44 64Z" {F}/>'
            f'<rect x="-74" y="66" width="148" height="34" rx="9" {S}/>',
    "keychain": f'<circle cx="-62" cy="-56" r="38" {S}/><circle cx="4" cy="0" r="34" {S}/><circle cx="4" cy="0" r="10" {F}/>'
                f'<path d="M-34 -30L-22 -20M28 24L110 106M84 80L102 62M98 94L114 78" {S}/>',
    "heater": f'<rect x="-110" y="-70" width="220" height="140" rx="18" {S}/><path d="M-80 -38H80M-80 -8H80M-80 22H40M-80 70V96M80 70V96" {S}/><circle cx="68" cy="22" r="9" {F}/>',
    "shawl": f'<path d="M-100 -90Q0 -60 100 -90L80 60Q0 90 -80 60Z" {S}/><path d="M-60 -40Q0 -18 60 -40M-55 0Q0 22 55 0" {S}/><path d="M-70 72V102M-40 80V110M-10 84V114M20 84V114M50 80V110" {S}/>',
    "incense": f'<path d="M-30 96L-12 -50M0 96L8 -62M30 96L30 -50" {S}/><path d="M-12 -50q-16 -20 0 -40q16 -20 0 -40M8 -62q14 -18 0 -36" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round" stroke-opacity=".7"/><rect x="-64" y="92" width="128" height="20" rx="10" {S}/>',
    "mala": "".join(f'<circle cx="{round(85 * __import__("math").cos(i * 0.4833 - 1.5708), 1)}" cy="{round(85 * __import__("math").sin(i * 0.4833 - 1.5708) - 15, 1)}" r="12" {F}/>' for i in range(13)) + f'<path d="M0 70V128M-14 128H14M-10 128L-16 150M10 128L16 150M0 128V152" {S}/>',
    "lights": f'<path d="M-130 -80Q-65 -30 0 -80Q65 -30 130 -80" {S}/><path d="M-90 -58V40M-30 -60V86M30 -60V70M90 -58V30" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="round"/>'
              f'<circle cx="-90" cy="52" r="13" {F}/><circle cx="-30" cy="98" r="13" {F}/><circle cx="30" cy="82" r="13" {F}/><circle cx="90" cy="42" r="13" {F}/><circle cx="-60" cy="0" r="9" {F}/><circle cx="60" cy="14" r="9" {F}/>',
    "candle": f'<rect x="-32" y="-22" width="64" height="112" rx="10" {S}/><path d="M0 -84Q26 -48 0 -30Q-26 -48 0 -84Z" {F}/><path d="M-76 100H76M-60 90Q0 120 60 90" {S}/>',
    "frame": f'<rect x="-112" y="-86" width="224" height="172" rx="10" {S}/><rect x="-88" y="-62" width="176" height="124" rx="4" {FS}/><circle cx="0" cy="-14" r="22" {S}/><path d="M-50 52Q0 4 50 52" {S}/>',
    "makeup": f'<rect x="-92" y="0" width="44" height="96" rx="8" {S}/><path d="M-86 0V-58L-54 -80V0Z" {F}/><circle cx="48" cy="34" r="58" {S}/><circle cx="48" cy="34" r="36" {FS}/>',
    "hamper": f'<rect x="-92" y="-18" width="184" height="118" rx="12" {S}/><rect x="-102" y="-50" width="204" height="34" rx="9" {S}/><path d="M0 -50V100M0 -50C-40 -100 -72 -58 0 -50C72 -58 40 -100 0 -50" {S}/>',
    "diffuser": f'<path d="M0 -84Q68 12 50 66Q0 104 -50 66Q-68 12 0 -84Z" {S}/><path d="M-18 -104q10 -14 0 -28M18 -104q10 -14 0 -28" {S}/><path d="M-64 104H64" {S}/><circle cx="0" cy="40" r="10" {F}/>',
    "plant": f'<path d="M-52 40H52L40 112H-40Z" {S}/><path d="M0 40Q-8 -20 -52 -62M0 40Q6 -40 22 -96M0 40Q26 -10 64 -40" {S}/><ellipse cx="-58" cy="-70" rx="22" ry="12" transform="rotate(-35 -58 -70)" {F}/><ellipse cx="24" cy="-104" rx="12" ry="22" {F}/><ellipse cx="70" cy="-46" rx="22" ry="12" transform="rotate(25 70 -46)" {F}/>',
    "flowers": f'<path d="M0 110L-40 -30M0 110L0 -60M0 110L40 -30" {S}/><path d="M-26 70H26" {S}/>' + "".join(f'<circle cx="{x}" cy="{y}" r="26" {FS}/><circle cx="{x}" cy="{y}" r="11" {F}/>' for x, y in ((-44, -52), (0, -84), (44, -52))),
    "vase": f'<path d="M-40 110Q-72 40 -40 0Q-24 -16 -24 -40H24Q24 -16 40 0Q72 40 40 110Z" {S}/><path d="M-34 -40H34M0 -40Q-10 -80 -32 -102M0 -40Q10 -92 26 -112" {S}/><path d="M-46 40H46" fill="none" stroke="#fff" stroke-width="5" stroke-opacity=".6"/>',
    "cushion": f'<path d="M-100 -88Q0 -68 100 -88Q80 0 100 88Q0 68 -100 88Q-80 0 -100 -88Z" {S}/><path d="M-48 -40L48 40M48 -40L-48 40" fill="none" stroke="#fff" stroke-width="5" stroke-opacity=".6" stroke-linecap="round"/><circle cx="0" cy="0" r="12" {F}/>',
    "runner": f'<rect x="-130" y="-28" width="260" height="56" rx="6" {S}/><path d="M-104 0l18 -12 18 12 18 -12 18 12 18 -12 18 12 18 -12 18 12 18 -12 18 12 18 -12" fill="none" stroke="#fff" stroke-width="5"/><path d="M-130 -16h-14M-130 0h-14M-130 16h-14M130 -16h14M130 0h14M130 16h14" {S}/>',
    "doormat": f'<rect x="-132" y="-72" width="264" height="144" rx="16" {S}/><rect x="-108" y="-48" width="216" height="96" rx="8" {FS}/><path d="M-62 0H62M-40 24H40" {S}/>',
    "throw": f'<rect x="-104" y="-64" width="208" height="124" rx="12" {S}/><path d="M-104 -4H104M-104 28H104" fill="none" stroke="#fff" stroke-width="5" stroke-opacity=".6"/><path d="M-84 60V86M-56 60V86M-28 60V86M0 60V86M28 60V86M56 60V86M84 60V86" {S}/>',
    "basket": f'<path d="M-100 -18H100L80 100H-80Z" {S}/><path d="M-92 22H92M-86 62H86M-40 -18L-30 100M0 -18V100M40 -18L30 100" fill="none" stroke="#fff" stroke-width="5" stroke-opacity=".7"/><path d="M-52 -18Q0 -92 52 -18" {S}/>',
    "organiser": f'<rect x="-84" y="-28" width="74" height="128" rx="10" {S}/><rect x="10" y="-6" width="74" height="106" rx="10" {S}/><path d="M-62 -28L-74 -104M-38 -28L-32 -112M32 -6L44 -88M58 -6L58 -72" {S}/>',
    "showpiece": f'<circle cx="0" cy="-62" r="26" {S}/><path d="M-46 62Q-52 -18 0 -30Q52 -18 46 62Z" {S}/><rect x="-74" y="66" width="148" height="32" rx="9" {S}/>',
    "bag": f'<rect x="-92" y="-44" width="184" height="156" rx="20" {S}/><path d="M-44 -44Q-44 -112 0 -112Q44 -112 44 -44" {S}/>',
}
ICONS["wallart"] = ICONS["painting"]
LABELS = {"watch": "Smart watch", "powerbank": "Power bank", "speaker": "Bluetooth speaker", "keyboard": "Keyboard & mouse",
          "cable": "Charging cable", "kettle": "Electric kettle", "mixer": "Mixer grinder", "bulb": "LED bulb",
          "container": "Storage set", "chopper": "Vegetable chopper", "tiffin": "Lunch box", "trimmer": "Beard trimmer",
          "hairdryer": "Hair dryer", "buddha": "Buddha statue", "clock": "Wall clock", "shelves": "Wall shelves",
          "moonlamp": "Moon lamp", "painting": "Wall painting", "shiva-painting": "Shiva painting", "idol": "Idol",
          "keychain": "Keychain", "bag": "Product", "heater": "Room heater", "shawl": "Shawl", "incense": "Incense sticks",
          "mala": "Mala", "lights": "String lights", "candle": "Candles & holders", "frame": "Photo frame", "makeup": "Makeup kit",
          "hamper": "Gift hamper", "diffuser": "Aroma diffuser", "plant": "Artificial plants", "flowers": "Artificial flowers",
          "vase": "Flower vase", "cushion": "Cushion covers", "runner": "Table runner", "doormat": "Doormat", "throw": "Sofa throw",
          "basket": "Storage basket", "organiser": "Desk organiser", "showpiece": "Showpiece", "wallart": "Wall art"}
# (pattern in the product title, artwork). First match wins; specific product types before generic ones.
RULES = [
    (r"smart ?watch|\bwatch\b", "watch"), (r"power ?bank", "powerbank"), (r"speaker", "speaker"),
    (r"keyboard", "keyboard"), (r"\bcable\b", "cable"), (r"kettle", "kettle"), (r"mixer|grinder|blender", "mixer"),
    (r"heater", "heater"), (r"diffuser|humidifier", "diffuser"),
    (r"\bbulb\b", "bulb"), (r"chopper", "chopper"), (r"tiffin|lunch ?box", "tiffin"), (r"container|canister", "container"),
    (r"trimmer|shaver", "trimmer"), (r"dryer", "hairdryer"), (r"shawl|\bstole\b|scarf", "shawl"),
    (r"makeup|lipstick|cosmetic", "makeup"), (r"agarbatti|incense", "incense"), (r"\bmala\b|rudraksha", "mala"),
    (r"buddha", "buddha"), (r"clock", "clock"), (r"shel(f|ves)", "shelves"), (r"moon ?(lamp|light)|night ?light|moon.*lamp", "moonlamp"),
    (r"string lights|fairy|curtain lights|net mesh", "lights"), (r"tea ?light|candle|\bdiya\b", "candle"),
    (r"key ?(ring|chain)", "keychain"), (r"photo frame|collage|gallery wall", "frame"),
    (r"hamper|dry fruit", "hamper"), (r"wall art", "wallart"), (r"\bvase\b", "vase"), (r"artificial plant|plants with pot", "plant"),
    (r"flower|\brose\b|baby.s breath", "flowers"), (r"cushion", "cushion"), (r"table runner", "runner"),
    (r"door ?mat", "doormat"), (r"\bthrow\b|blanket", "throw"), (r"basket", "basket"),
    (r"organi[sz]er|pen holder|pen stand", "organiser"),
    (r"(painting|canvas).*(shiva|mahadev)|(shiva|mahadev).*(painting|canvas)", "shiva-painting"),
    (r"painting|canvas", "painting"),
    (r"idol|murti|(shiva|mahadev|hanuman|ganesh|ganesha|krishna|radha|lakshmi|durga|nataraja).*(statue|showpiece|figurine)", "idol"),
    (r"statue|showpiece|figurine|sculpture", "showpiece"),
]
CATEGORY_DEFAULT = {"Shiva Paintings": "shiva-painting", "Deity Paintings": "painting", "Car Dashboard Idols": "idol",
                    "Keychains": "keychain"}
# (background tint, deeper tint, accent) - calm surfaces with the brand colours as accents only
PALETTES = [("#fbf1f6", "#f3e1eb", "#b0006a"), ("#f4f1fb", "#e6e0f5", "#5a3aa6"), ("#eef6fa", "#dcebf3", "#146b96")]


def product_type(p):
    t = (p.get("title") or "").lower()
    for pattern, kind in RULES:
        if re.search(pattern, t):
            return kind
    return CATEGORY_DEFAULT.get(p.get("category"), "bag")


def key(p):
    return p.get("asin") or hashlib.sha1((p.get("url") or p.get("title", "")).encode()).hexdigest()[:10].upper()


def short_name(title, limit=56):
    """The product's own name for the tile: drop pack/size noise after separators, cut at a word boundary."""
    t = re.split(r"\s[|(\[]|,\s(?=\d)|\s-\s", (title or "").strip())[0].strip()
    if len(t) > limit:
        t = t[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "…"
    return t


def wrap(text, width=30, lines=2):
    out, cur = [], ""
    for w in text.split():
        if len(cur) + len(w) + (1 if cur else 0) <= width:
            cur = f"{cur} {w}".strip()
        else:
            out.append(cur)
            cur = w
            if len(out) == lines:
                break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and " ".join(out) != text and not out[-1].endswith("…"):
        out[-1] = out[-1].rstrip(",;:-") + "…"
    return out


def tile_svg(p):
    """Image-unavailable state, NOT a product picture: a neutral panel that says the photo isn't shown here.
    No product artwork, icon or name (the card's real title and Amazon button sit right below it).
    data-asin / data-kind stay as metadata for mapping checks."""
    k, kind = key(p), product_type(p)
    title = html.escape(p.get("title", ""))
    g = 'fill="none" stroke="#a39dab" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"'
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
            f'data-asin="{html.escape(k)}" data-kind="{kind}" data-version="{TILE_VERSION}" role="img" '
            f'aria-label="Product photo not available here. {TILE_NOTE}.">'
            f'<title>Photo not available: {title}</title>'
            f'<rect width="{W}" height="{H}" fill="#f2f1f4"/>'
            f'<g transform="translate(400 190)"><rect x="-62" y="-48" width="124" height="96" rx="14" {g}/>'
            f'<path d="M-44 30L-12 -4L10 18L24 6L44 30" {g}/><circle cx="22" cy="-20" r="9" {g}/>'
            f'<path d="M-70 -62L70 62" {g}/></g>'
            f'<text x="400" y="318" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" font-size="27" '
            f'font-weight="700" fill="#45404d">Product photo not shown here</text>'
            f'<text x="400" y="356" text-anchor="middle" font-family="Helvetica,Arial,sans-serif" font-size="21" '
            f'fill="#6b6575">{TILE_NOTE}</text></svg>\n')


# ------------------------------------------------------------------ validation

def validate(entry, asin, site=SITE):
    """None if the mapped image is usable for this product, else the reason."""
    if not entry or not entry.get("image_url"):
        return "no image"
    if entry.get("asin") and entry["asin"] != asin:
        return f"mapping is for {entry['asin']}, not {asin}"
    url = entry["image_url"]
    if url.startswith("/"):
        f = site / url.lstrip("/").split("?")[0]
        if ".." in url or not f.is_file():
            return f"local image missing: {url}"
        data = f.read_bytes()
        if f.suffix == ".svg":
            try:
                root = ET.fromstring(data)
            except ET.ParseError:
                return "invalid SVG"
            if root.get("data-asin") and root.get("data-asin") != asin:
                return f"image belongs to {root.get('data-asin')}, not {asin}"
            return None
        if f.suffix == ".png" and data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) > 1000:
            return None
        if f.suffix in (".jpg", ".jpeg") and data[:3] == b"\xff\xd8\xff":
            return None
        if f.suffix == ".webp" and data[8:12] == b"WEBP":
            return None
        return "unsupported or corrupt local image"
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or not u.netloc:
        return "image URL must be https"
    if entry.get("image_source") not in PHOTO_SOURCES:
        return f"photo source not authorized: {entry.get('image_source') or 'none'}"
    if entry.get("expires_at") and str(entry["expires_at"]) < dt.datetime.now(dt.timezone.utc).isoformat():
        return "Creators API image URL older than 24 h (must be refreshed)"
    if entry.get("image_source") == "brand_official":
        if "amazon" in u.netloc:
            return "Amazon images only via Amazon's API"
        if not (entry.get("license_note") or "").strip() or not (entry.get("source_page") or "").startswith("https://"):
            return "brand image needs a permission note and the https page it came from"
        if entry.get("match") not in ("exact", "variant") or (entry.get("match") == "variant" and not entry.get("variant_note")):
            return "needs_review: say whether the photo is the exact product or which variant it shows"
        if not re.search(r"\.(jpe?g|png|webp)(\?|$)", u.path.lower()):
            return "brand image must be a .jpg, .png or .webp URL"
        return None
    if u.netloc not in PHOTO_HOSTS:
        return f"image host not allowed: {u.netloc}"
    if "amazon" in u.netloc and entry.get("image_source") not in ("pa-api", "creators-api"):
        return "Amazon images only via Amazon's API"
    return None


# ------------------------------------------------------------------ sources

def source_photo(p):
    if p.get("image_url"):
        return {"image_url": p["image_url"], "image_source": p.get("image_source", ""), "kind": "photo"}
    return None


def source_owner(p, site=SITE):
    import image_library as lib
    e = lib.entry_for(key(p), site)
    if e and e.get("source") == "owner":
        return {"image_url": e["path"], "image_source": "owner", "kind": "photo", "store_local": True, "sha256": e.get("sha256")}
    return None


def source_creators(p):
    """Fresh (< 24 h) Amazon Creators API image URL for an Amazon product, or None."""
    if p.get("store", "amazon") != "amazon":
        return None
    import amazon_creators as ac
    c = ac.cached_image(key(p))
    if not c:
        return None
    return {"image_url": c["url"], "image_source": "creators-api", "kind": "photo", "store_local": False,
            "expires_at": c.get("expires_at"), "width": c.get("width"), "height": c.get("height")}


def source_representative(p, site=SITE):
    import image_library as lib
    e = lib.entry_for(key(p), site)
    if e and e.get("source") == "openverse":
        return {"image_url": e["path"], "image_source": "openverse", "kind": "representative", "store_local": True,
                "license": e.get("license"), "license_version": e.get("license_version"), "license_url": e.get("license_url"),
                "attribution": e.get("attribution", ""), "credit_url": e.get("foreign_landing_url"),
                "photo_title": e.get("title"), "creator": e.get("creator"), "sha256": e.get("sha256")}
    return None


def has_exact_photo(p, site=SITE):
    """True when an exact product photo (owner / product feed / Creators API / brand with permission) is available."""
    for cand in (source_owner(p, site), source_photo(p), source_creators(p), source_brand(p)):
        if cand and not validate({"asin": key(p), **cand}, key(p), site):
            return True
    return False


def source_brand(p, path=None):
    """Owner-curated official brand/manufacturer photo (data/brand-images.json). Only listed with the page it came
    from and a permission note; nothing is downloaded: the site loads the brand's URL, and falls back if it breaks."""
    rows = json.loads((path or BRAND_IMAGES).read_text()) if (path or BRAND_IMAGES).exists() else {}
    e = rows.get(key(p)) if isinstance(rows, dict) else None
    if not e or not e.get("image_url"):
        return None
    return {"image_url": e["image_url"], "image_source": "brand_official", "kind": "brand",
            "source_page": e.get("source_page", ""), "license_note": e.get("license_note", ""),
            "match": e.get("match", ""), "variant_note": e.get("variant_note", "")}


def creators_api_status():
    """Amazon Creators API (OAuth 2.0 client credentials). Eligibility: Associates account in final accepted
    status with ~10 qualifying sales in the last 30 days in that marketplace. Not configured yet."""
    import gs_common as gs
    status, missing = gs.integration_status("AMAZON_CREATORS_CLIENT_ID", "AMAZON_CREATORS_CLIENT_SECRET")
    return status, missing


def source_tile(p, site=SITE, write=True):
    k = key(p)
    f = site / "img" / "p" / f"{k}.svg"
    if write:
        f.parent.mkdir(parents=True, exist_ok=True)
        svg = tile_svg(p)
        if not f.exists() or f.read_text() != svg:
            f.write_text(svg)
    return {"image_url": f"/img/p/{k}.svg", "image_source": "goingsocial-tile", "kind": "tile"} if f.exists() else None


def pin_fallback(p, site=SITE):
    f = site / "pins" / "p" / f"{key(p)}.png"
    return f"/pins/p/{key(p)}.png" if f.exists() else None


def image_status(entry):
    """verified_exact: official API photo for this ASIN (or the owner's own photo of it), or a brand photo marked exact.
    verified_variant: brand photo of a stated variant. unavailable: no photo, the labelled illustration is shown."""
    kind, src = entry.get("kind"), entry.get("image_source")
    if kind == "photo" and src in ("creators-api", "pa-api", "owner", "network-feed"):
        st = {"image_status": "verified_exact", "image_product_match": "asin"}
    elif kind == "representative":
        st = {"image_status": "representative", "image_product_match": "category", "image_label": REP_LABEL}
    elif kind == "brand":
        st = {"image_status": "verified_exact" if entry.get("match") == "exact" else "verified_variant",
              "image_product_match": entry.get("match"), "image_variant": entry.get("variant_note", "")}
    else:
        st = {"image_status": "unavailable", "image_fallback_type": "photo_unavailable_panel"}
    return st


def resolve(p, mapping=None, site=SITE, write=True):
    """Best valid image for p: (entry or None, reasons tried). Entry includes 'fallbacks' for the browser."""
    k = key(p)
    tried = []
    tile = source_tile(p, site, write)
    for cand in (source_owner(p, site), source_photo(p), source_creators(p), source_brand(p), source_representative(p, site), tile):
        if not cand:
            continue
        entry = {"asin": k, **cand}
        why = validate(entry, k, site)
        if why:
            tried.append(f"{cand['kind']}: {why}")
            continue
        fallbacks = []  # on a load error the browser shows the compact "Photo on <store>" panel
        return {**entry, "fallbacks": fallbacks, "verified": True, "matched_by": "asin",
                **image_status(entry), "image_alt": p.get("title", "")}, tried
    return None, tried


def resolve_all(products, site=SITE, write=True, save=True):
    """Returns (shown_products, missing[(product, reasons)], mapping). Saves data/product-images.json."""
    old = json.loads(MAP.read_text()) if MAP.exists() and save else {}
    mapping, shown, missing = {}, [], []
    now = dt.datetime.now().isoformat(timespec="minutes")
    for p in products:
        entry, tried = resolve(p, site=site, write=write)
        if entry:
            prev = old.get(entry["asin"], {})
            same = prev.get("image_url") == entry["image_url"]
            mapping[entry["asin"]] = {**entry, "verified_at": prev.get("verified_at") if same else now}
            shown.append(p)
        else:
            missing.append((p, tried or ["no image source"]))
    if save:
        MAP.parent.mkdir(parents=True, exist_ok=True)
        MAP.write_text(json.dumps(mapping, indent=1, ensure_ascii=False) + "\n")
        write_report(mapping, missing)
    return shown, missing, mapping


def write_report(mapping, missing):
    status, need = creators_api_status()
    kinds = {}
    for m in mapping.values():
        kinds[m["kind"]] = kinds.get(m["kind"], 0) + 1
    total = len(mapping) + len(missing)
    real = kinds.get("photo", 0) + kinds.get("brand", 0)
    local = sum(1 for m in mapping.values() if m.get("store_local"))
    remote = sum(1 for m in mapping.values() if m.get("image_url", "").startswith("https://"))
    temporary = sum(1 for m in mapping.values() if m.get("expires_at"))
    seen, dups = {}, []
    for a, m in mapping.items():
        if m["kind"] in ("photo", "brand", "representative"):
            ident = m.get("sha256") or m["image_url"]  # same picture under two file names counts too
            if ident in seen:
                dups.append(f"{a} = {seen[ident]}")
            seen.setdefault(ident, a)
    lines = [f"# Product images ({dt.date.today()})", "",
             f"- Products: {total}",
             f"- Real product photos: {real} ({kinds.get('photo', 0)} official API/owner, {kinds.get('brand', 0)} brand-official)",
             f"- Representative licensed photos (labelled \"{REP_LABEL}\", CC attribution): {kinds.get('representative', 0)}",
             f"- Photo not available (compact panel, title + store button shown): {kinds.get('tile', 0)}",
             f"- Stored locally: {local} · served from the source's URL: {remote} · temporary (24 h refresh): {temporary}",
             f"- Duplicate images across products: {len(dups)}" + (f" ({'; '.join(dups[:5])})" if dups else ""),
             f"- Real-photo coverage: {round(100 * real / total) if total else 0}% (target 80%)",
             f"- Products with a verified image: {len(mapping)} ({', '.join(f'{v} {k}' for k, v in sorted(kinds.items())) or 'none'})",
             f"- Products hidden because no valid image exists: {len(missing)}",
             f"- Amazon Creators API (real product photos): {status}" + (f" (needs {', '.join(need)})" if need else ""), ""]
    statuses = {}
    for m in mapping.values():
        statuses[m.get("image_status", "?")] = statuses.get(m.get("image_status", "?"), 0) + 1
    lines += [f"- By status: {', '.join(f'{v} {k}' for k, v in sorted(statuses.items()))}", "",
              "Sources that can add real photos: Amazon Creators API (eligibility: ~10 qualifying sales in 30 days), "
              "owner-curated brand photos with permission (data/brand-images.json), the owner's own photos.", ""]
    need = [(a, m) for a, m in mapping.items() if m.get("image_status") == "unavailable"]
    if need:
        titles = {}
        try:
            titles = {key(x): x.get("title", "") for x in json.loads((ROOT / "data" / "products.json").read_text())}
        except Exception:
            pass
        lines += [f"## Products still needing an exact photo ({len(need)})", ""] + [
            f"- {a} {titles.get(a, m.get('image_alt', ''))[:80]}" for a, m in sorted(need)] + [""]
    if missing:
        lines += ["## Missing images (not shown on the site)", ""] + [
            f"- {key(p)} {p.get('title', '')[:70]}: {'; '.join(r)}" for p, r in missing]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n")


# ------------------------------------------------------------------ HTML

ONERROR = ("var f=(this.dataset.fb||'').split('|').filter(Boolean);"
           "if(f.length){this.dataset.fb=f.slice(1).join('|');this.src=f[0];}"
           "else{this.onerror=null;var m=this.parentNode;m.classList.add('noimg');m.setAttribute('data-note','Product photos on the store page');this.remove();}")


LICENSE_NAMES = {"cc0": "CC0", "pdm": "Public Domain Mark", "by": "CC BY"}


def credit_parts(entry):
    """(title, creator, licence label, licence url, source url) for a representative photo (TASL attribution)."""
    lic = LICENSE_NAMES.get(entry.get("license") or "", (entry.get("license") or "").upper())
    if entry.get("license") == "by" and entry.get("license_version"):
        lic += f" {entry['license_version']}"
    return ((entry.get("photo_title") or "Untitled").strip()[:90], (entry.get("creator") or "").strip()[:60], lic,
            entry.get("license_url") or "", entry.get("credit_url") or "")


def store_note(store_label="the store"):
    return f"Photo on {store_label}"


def media_html(entry, alt, cls="media", eager=False, note=None):
    """<div class="media"> with the image. No photo -> a compact, theme-aware panel ("Photo on Amazon"), rendered in
    HTML/CSS (not an image), same box size so cards stay aligned. Representative photos carry a "Similar item" tag.
    On load error the browser walks the fallbacks and finally shows the same panel (never a broken-image icon)."""
    e = html.escape
    note = note or "Photos on the store page"
    if entry["kind"] == "tile":
        return f'<div class="{cls} noimg" data-note="{e(note)}" role="img" aria-label="{e(note)}"></div>'
    photo = entry["kind"] in ("photo", "brand")
    rep = entry["kind"] == "representative"
    alt_txt = alt if photo else f"{REP_LABEL} (not the exact product): {alt}"
    tag = f'<span class="media__tag">{REP_LABEL}</span>' if rep else ""
    title = f' title="{e(entry.get("attribution", ""))}"' if rep and entry.get("attribution") else ""
    onerr = ONERROR.replace("Product photos on the store page", note)
    return (f'<div class="{cls}{" photo" if photo else ""}{" rep" if rep else ""}"{title}><img src="{e(entry["image_url"])}" alt="{e(alt_txt)}" '
            f'width="{W}" height="{H}" {"" if eager else "loading=\"lazy\" "}decoding="async" '
            f'data-fb="{e("|".join(entry.get("fallbacks", [])))}" onerror="{onerr}">{tag}</div>')


CSS = (".media { aspect-ratio:16/10; border-radius:12px; overflow:hidden; background:var(--chip); margin:-4px -4px 4px; }\n"
       "  .media img { width:100%; height:100%; object-fit:cover; display:block; }\n"
       "  .media.photo { background:#fff; } .media.photo img { object-fit:contain; padding:8px; }")


STATIC_CARD = re.compile(r'(<article class="card" id="p-([A-Z0-9]{10})">)'
                         r'(\s*<div class="media[^"]*"[^>]*>(?:<img [^>]*>)?(?:<span class="media__tag">[^<]*</span>)?</div>)?')


def inject_static(site=SITE, images=None, products=None):
    """Hand-written pages (guides made by gen_seo_pages.py): add/refresh the image in every
    <article class="card" id="p-ASIN">, add the .media CSS, and drop cards whose product has no image.
    Idempotent. Returns {page: cards_with_images}."""
    images = images if images is not None else {}
    by_asin = {key(p): p for p in (products or [])}
    done = {}
    for f in Path(site).rglob("*.html"):
        text = f.read_text(encoding="utf-8")
        if 'class="card" id="p-' not in text:
            continue
        count = [0]

        def sub(m):
            k = m.group(2)
            entry = images.get(k) or (resolve(by_asin[k], site=site, write=False)[0] if k in by_asin else None)
            if not entry:
                return m.group(1) + '<!--no-image-->'
            count[0] += 1
            return m.group(1) + "\n      " + media_html(entry, (by_asin.get(k) or {}).get("title", ""))
        text = STATIC_CARD.sub(sub, text)
        # cards without an image are removed entirely
        text = re.sub(r'\s*<article class="card" id="p-[A-Z0-9]{10}"><!--no-image-->.*?</article>', "", text, flags=re.S)
        if ".media {" not in text and "</style>" in text:
            text = text.replace("</style>", "  " + CSS + "\n</style>", 1)
        f.write_text(text, encoding="utf-8")
        done[f.relative_to(site).as_posix()] = count[0]
    return done


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    products = json.loads((ROOT / "data" / "products.json").read_text())
    shown, missing, mapping = resolve_all(products)
    print(f"images: {len(shown)} shown, {len(missing)} missing (see {REPORT.relative_to(ROOT)})")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.exit(main())
