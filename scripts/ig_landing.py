"""/ig.html: the page behind the Instagram bio link of @bholenath.ki.katha. Built for a phone, in Hindi, stand-alone.

Why it does not use the shared shop layout (30 Dec 2026): on a phone the first screen was a laptop coupon, a cookie box and a
Telegram bar; 2.7K profile visits gave 5 link taps in 30 days. This page has one job: from a reel to a product.
Rules kept: real catalogue products only, Instagram tracking ID, no prices, no store photos (Amazon terms), visible '#ad'.
The pictures are the owner's own reel art and never stand in for a product photo."""
import html
import re

HANDLE = "bholenath.ki.katha"
APP = "https://play.google.com/store/apps/details?id=com.goingsocial.shivoham&referrer=utm_source%3Dinstagram%26utm_medium%3Dbio"
WALLPAPERS = "https://going-social-apps.web.app/hi/mahadev-wallpaper/?utm_source=instagram&utm_medium=social&utm_campaign=ig_page"
# (section id, heading, line under it, [(ASIN, Hindi name, what to check)]). An item that leaves the catalogue disappears here too.
PICKS = [
    ("shiva", "घर की दीवार के लिए", "लेने से पहले दीवार की जगह नाप लें।", [
        ("B0C2KG7KM8", "आदियोगी शिव पेंटिंग", "5 हिस्सों का सेट"),
        ("B0DHTZWZDG", "शिव जी की बड़ी पेंटिंग", "फ्रेम के साथ, 27x48"),
        ("B0GV9DND8V", "शिव परिवार की पेंटिंग", "दीवार पर टाँगने वाली"),
        ("B0D35XL1N2", "महादेव LED वॉल हैंगिंग", "रोशनी वाली"),
        ("B0D7MM7SLT", "पीतल का त्रिशूल, ॐ और स्वस्तिक", "दीवार के लिए"),
    ]),
    ("car-idols", "गाड़ी के लिए", "डैशबोर्ड पर ऐसी जगह रखें जहाँ से सड़क साफ़ दिखे।", [
        ("B0D9KB25P5", "महादेव मूर्ति, डैशबोर्ड वाली", "12.7 सेमी"),
        ("B084FFQK38", "शिव जी, ऐक्रेलिक", "दोनों तरफ़ से दिखने वाली"),
        ("B08X3T1R7H", "शिव परिवार, टाँगने वाला", "गाड़ी के लिए"),
    ]),
    ("keychains", "हमेशा साथ रखने के लिए", "छोटी चीज़ें, तोहफ़े में भी अच्छी।", [
        ("B0B18R54LD", "पंचमुखी रुद्राक्ष माला", "108 दाने"),
        ("B09WK9BG2J", "त्रिशूल, डमरू, रुद्राक्ष कीचेन", "चाबी के लिए"),
        ("B0D1R4P5JH", "महादेव कीचेन", "ब्रॉन्ज़ रंग"),
    ]),
    ("pooja", "रोज़ की पूजा के लिए", "रोज़ काम आने वाला सामान।", [
        ("B089QT2XKN", "पीतल की पूजा थाली", "8 इंच, सामान के साथ"),
        ("B0BGM5VH4S", "चंदन अगरबत्ती", "कम धुएँ वाली"),
        ("B0CP9VC4TY", "अगरबत्ती, 6 खुशबू", "100 स्टिक"),
    ]),
]
TITLE_OF = {s: t for s, t, _, _ in PICKS}
CSS = """
@font-face{font-family:Rozha;src:url(/assets/fonts/rozha-one-ig.woff2) format("woff2");font-display:swap}
*{box-sizing:border-box}html{scroll-behavior:smooth;-webkit-text-size-adjust:100%}
body{margin:0;background:#0b1626;color:#eef1f6;font:17px/1.55 "Noto Sans Devanagari","Kohinoor Devanagari",system-ui,sans-serif}
a{color:inherit}h1,h2{font-family:Rozha,"Noto Serif Devanagari",serif;font-weight:400;margin:0;line-height:1.25}
a:focus-visible,summary:focus-visible{outline:3px solid #ffd27a;outline-offset:3px;border-radius:8px}
.wrap{max-width:560px;margin:0 auto}
.hero{position:relative;height:min(58svh,520px);min-height:380px;overflow:hidden}
.hero img{width:100%;height:100%;object-fit:cover;object-position:50% 18%;display:block}
.hero:after{content:"";position:absolute;inset:38% 0 0;background:linear-gradient(#0b162600,#0b1626d9 62%,#0b1626)}
.hero div{position:absolute;z-index:1;left:20px;right:20px;bottom:8px}
h1{font-size:clamp(38px,11.5vw,54px);color:#fff}
.hero p{margin:4px 0 0;color:#dbe3ef}
.jump{display:flex;gap:8px;overflow-x:auto;padding:14px 20px 4px;scrollbar-width:none}.jump::-webkit-scrollbar{display:none}
.jump a{flex:none;display:flex;align-items:center;min-height:44px;padding:0 16px;border:1px solid #46587a;border-radius:22px;text-decoration:none;font-size:15px}
section{padding:30px 20px 0;scroll-margin-top:8px}h2{font-size:29px;color:#ffd99a}
.sub{margin:2px 0 8px;color:#b3c0d4;font-size:15px}
ul{list-style:none;margin:0;padding:0}
.it{display:flex;align-items:center;gap:14px;min-height:76px;padding:12px 0;border-bottom:1px solid #22324d;text-decoration:none}
.it span:first-child{flex:1;min-width:0}.it b{display:block;font-weight:600;font-size:18px;line-height:1.35}.it small{color:#b3c0d4;font-size:14.5px}
.go{flex:none;display:flex;align-items:center;min-height:44px;padding:0 16px;border-radius:22px;background:#f3b552;color:#1d1202;font-weight:700;font-size:15px}
.it:active .go{background:#ffd27a}
.ff-today .it{border-bottom:0;padding-bottom:4px}.wl{display:inline-flex;align-items:center;min-height:44px;font-size:15px;color:#ffd99a}
.ff-today li{border-bottom:1px solid #22324d}
summary{display:flex;align-items:center;min-height:48px;cursor:pointer;color:#ffd99a;font-size:16px}
.app{position:relative;margin-top:40px;padding:0}.app img{display:block;width:100%;height:auto}
.app div{padding:0 20px;margin-top:-34px;position:relative}.app:before{content:"";position:absolute;inset:0 0 auto;height:70px;background:linear-gradient(#0b1626,#0b162600);z-index:1}
.app p{margin:6px 0 14px;color:#dbe3ef}.big{display:inline-flex;align-items:center;min-height:50px;padding:0 22px;border-radius:25px;background:#eef1f6;color:#0b1626;font-weight:700;text-decoration:none}
.foot{padding:36px 20px 120px;color:#a9b7cc;font-size:14px}.foot a{display:inline-flex;align-items:center;min-height:44px;margin-right:18px}
#gs-consent{left:0!important;right:0!important;bottom:0!important;max-width:none!important;border-radius:0!important;padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px))!important;font-size:13px!important}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""


JS = """addEventListener('load',function(){if(window.gsTrack)gsTrack('ig_landing_view',{placement:'ig'})});
document.addEventListener('click',function(v){var a=v.target.closest&&v.target.closest('[data-ig-cat]');if(a&&window.gsTrack)gsTrack('ig_category_click',{category:a.getAttribute('data-ig-cat'),placement:'ig'})});"""


def e(s):
    return html.escape(str(s), quote=True)


def row(p, name, note, url, sid):
    k = e(p.get("asin") or "")
    go = "Amazon पर देखें" if re.match(r"https://www\.amazon\.in/", url) else "Wishlink पर देखें" if "wishlink.com/" in url else "स्टोर पर देखें"
    return (f'<li><a class="it" href="{e(url)}" target="_blank" rel="sponsored nofollow noopener" data-key="{k}" data-placement="ig-{sid}">'
            f'<span><b>{e(name)}</b><small>{e(note)}</small></span><span class="go">{go}</span></a></li>')


# First on the page (31 Dec 2026): the reels bring devotees, not shoppers, so the free things come before the products.
FREE = ('<section id="free" aria-labelledby="h-free"><h2 id="h-free">महादेव के फ्री वॉलपेपर</h2>'
        '<p class="sub">अपने फ़ोन पर महादेव को सजाएँ। कोई पैसा नहीं।</p><ul>'
        f'<li><a class="it" href="{e(WALLPAPERS)}" target="_blank" rel="noopener" data-ig-cat="free-wallpaper"><span><b>12 वॉलपेपर</b><small>सीधे डाउनलोड करें</small></span><span class="go">फ्री में लें</span></a></li>'
        f'<li><a class="it" href="{e(APP)}" target="_blank" rel="noopener" data-ig-cat="shivoham-app"><span><b>शिवोहम ऐप</b><small>वॉलपेपर और श्लोक, Android के लिए</small></span><span class="go">ऐप खोलें</span></a></li>'
        '</ul></section>')


def render(products, sections, featured, url_for):
    """products: catalogue; sections: build_site.ig_sections(); featured: [(product, wishlink url, Hindi label)]; url_for(p): tagged link."""
    by = {str(p.get("asin", "")).upper(): p for p in products if p.get("asin")}
    top = {p["asin"] for p, _, _ in featured}
    today = ""
    if featured:
        lis = "".join(row(p, label, "रील से जुड़ी चीज़", url_for(p), "today").replace("</li>", "")
                      + ("" if wl == url_for(p) else f'<a class="wl" href="{e(wl)}" target="_blank" rel="sponsored nofollow noopener">Wishlink पर देखें</a>') + "</li>"
                      for p, wl, label in featured)
        today = ('<section class="ff-today" aria-labelledby="h-ff-today"><h2 id="h-ff-today">आज की कथा से जुड़ी चीज़</h2>'
                 f'<p class="sub">फोटो और आज की कीमत स्टोर पर दिखेगी। #ad · affiliate link</p><ul>{lis}</ul></section>')
    blocks, jump = [], []
    rest = {sid: items for sid, _, items in sections}
    for sid, title, sub, picks in PICKS:
        chosen = [(by[a], n, t) for a, n, t in picks if a in by and a not in top]
        used = {p["asin"] for p, _, _ in chosen} | top
        shiv = [p for p in rest.get(sid, []) if p.get("asin") not in used and re.search(r"shiv|mahadev|adiyogi|trishul|nataraja", p["title"], re.I)]
        if not chosen:
            chosen, shiv = [(p, p["title"], "") for p in (shiv or rest.get(sid, []))[:5]], []
        if not chosen:
            continue
        more = (f'<details><summary>और {len(shiv)} देखें</summary><ul>{"".join(row(p, p["title"], "", url_for(p), sid) for p in shiv)}</ul></details>'
                if shiv else "")
        jump.append(f'<a href="#{sid}" data-ig-cat="{sid}">{e(title)}</a>')
        blocks.append(f'<section id="{sid}" aria-labelledby="h-{sid}"><h2 id="h-{sid}">{e(title)}</h2><p class="sub">{e(sub)}</p>'
                      f'<ul>{"".join(row(p, n, t, url_for(p), sid) for p, n, t in chosen)}</ul>{more}</section>')
    empty = "" if blocks else '<section><p>अभी कोई चीज़ नहीं है। थोड़ी देर बाद देखें।</p></section>'
    return f"""<!doctype html>
<html lang="hi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>भोलेनाथ की कथा: महादेव का सामान</title>
<meta name="description" content="@{HANDLE} की रील से जुड़ी चीज़ें: शिव पेंटिंग, गाड़ी की मूर्ति, रुद्राक्ष माला और पूजा का सामान।">
<meta name="robots" content="noindex, follow">
<link rel="canonical" href="https://goingsocial-deals.netlify.app/ig.html">
<meta name="theme-color" content="#0b1626">
<link rel="icon" href="/favicon.ico?v=2" sizes="any">
<meta property="og:title" content="भोलेनाथ की कथा: महादेव का सामान">
<meta property="og:type" content="website">
<meta property="og:url" content="https://goingsocial-deals.netlify.app/ig.html">
<meta property="og:image" content="https://goingsocial-deals.netlify.app/assets/ig/nandi.jpg">
<meta name="twitter:card" content="summary_large_image">
<link rel="preload" as="image" href="/assets/ig/nandi.webp" type="image/webp">
<style>{CSS}</style>
</head>
<body data-ig-landing="1">
<main class="wrap" id="main" tabindex="-1">
<div class="hero"><picture><source srcset="/assets/ig/nandi.webp" type="image/webp"><img src="/assets/ig/nandi.jpg" width="720" height="1280" alt="नंदी के साथ विश्राम करते महादेव" fetchpriority="high"></picture>
<div><h1>भोलेनाथ की कथा</h1><p>फ्री वॉलपेपर और चुना हुआ सामान</p></div></div>
<nav class="jump" aria-label="चीज़ें">{"".join(jump)}</nav>
{FREE}
{today}
{"".join(blocks)}{empty}
<section class="app" aria-labelledby="h-app"><img src="/assets/ig/shivling.webp" width="720" height="470" loading="lazy" alt="बादलों के बीच शिवलिंग के सामने झुका भक्त"><div><h2 id="h-app">महादेव के वॉलपेपर</h2>
<p>हमारा शिवोहम ऐप, Android फ़ोन के लिए।</p><a class="big" href="{e(APP)}" target="_blank" rel="noopener">Google Play पर खोलें</a></div></section>
<div class="foot"><p>इस पेज के Amazon और Wishlink लिंक affiliate लिंक हैं। आपके खरीदने पर हमें कमीशन मिल सकता है, आपकी कीमत नहीं बढ़ती। सामान स्टोर बेचता है, हम नहीं।</p>
<p lang="en">As an Amazon Associate we earn from qualifying purchases.</p>
<a href="https://www.instagram.com/{HANDLE}/" rel="noopener">Instagram</a><a href="/privacy.html">Privacy</a><a href="/affiliate-disclosure.html">Affiliate disclosure</a></div>
</main>
<script>{JS}</script>
</body>
</html>
"""
