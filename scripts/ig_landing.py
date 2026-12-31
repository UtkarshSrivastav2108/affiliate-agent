"""/ig.html: the page behind the Instagram bio link of @bholenath.ki.katha. Built for a phone, in Hindi, stand-alone.

Why it does not use the shared shop layout (30 Dec 2026): on a phone the first screen was a laptop coupon, a cookie box and a
Telegram bar; 2.7K profile visits gave 5 link taps in 30 days. This page has one job: from a reel to a product.
Rules kept: real catalogue products only, Instagram tracking ID, no prices, no store photos (Amazon terms), visible '#ad'.
The pictures are the owner's own reel art and never stand in for a product photo."""
import html
import re

HANDLE = "bholenath.ki.katha"
APP = "https://play.google.com/store/apps/details?id=com.goingsocial.shivoham&referrer=utm_source%3Dinstagram%26utm_medium%3Dbio%26utm_campaign%3Dshop_page"
WALLPAPERS = "https://goingsocial.netlify.app/apps/hi/mahadev-wallpaper/?utm_source=instagram&utm_medium=social&utm_campaign=ig_page"
# (section id, heading, line under it, [(ASIN, Hindi name, what to check)]). An item that leaves the catalogue disappears here too.
# First group (owner, 31 Dec 2026): each ready reel names one of these and says "link profile par hai". The first three are the reels of 2, 3 and 4 Jan 2027.
# No photos: we hold no licensed photo of these exact products, and store photos may only come from Amazon's API.
REEL = [
    ("B084FFQK38", "शिव जी की मूर्ति, गाड़ी के लिए", "ऐक्रेलिक, दोनों तरफ़ से दिखने वाली"),
    ("B0B18R54LD", "पंचमुखी रुद्राक्ष माला", "108 दाने"),
    ("B09WK9BG2J", "त्रिशूल, डमरू, रुद्राक्ष कीचेन", "चाबी के लिए"),
    ("B0D7MM7SLT", "पीतल का त्रिशूल, ॐ और स्वस्तिक", "मुख्य दरवाज़े के लिए"),
    ("B0GGRWS65G", "त्रिशूल, ॐ और डमरू वाली मूर्ति", "रेज़िन, 4.5 इंच"),
    ("B0CWY34GHS", "शिव जी की पेंटिंग, 5 पैनल", "फ्रेम के साथ"),
    ("B089QT2XKN", "पीतल की पूजा थाली", "8 इंच, सामान के साथ"),
    ("B0C2KG7KM8", "आदियोगी शिव पेंटिंग", "5 हिस्सों का सेट"),
    ("B0BGM5VH4S", "चंदन अगरबत्ती", "रोज़ की पूजा के लिए"),
    ("B0D35XL1N2", "महादेव LED वॉल हैंगिंग", "रोशनी वाली"),
    ("B0GV9DND8V", "शिव परिवार की पेंटिंग", "दीवार पर टाँगने वाली"),
    ("B0D9KB25P5", "महादेव मूर्ति, डैशबोर्ड वाली", "12.7 सेमी"),
    ("B0CP9VC4TY", "अगरबत्ती, 6 खुशबू", "100 स्टिक"),
    ("B0FM3NXJP2", "ध्यान में शिव जी की फोटो", "फ्रेम के साथ"),
    ("B0DHTZWZDG", "शिव जी की बड़ी पेंटिंग", "फ्रेम के साथ, 27x48"),
    ("B09MMFCCX2", "त्रिशूल, ॐ, स्वस्तिक कीचेन", "मेटल"),
    ("B0FWKK76M1", "कमल वाला दीया स्टैंड", "टीलाइट के लिए"),
]
BEFORE_APP = 17   # all reel products come before the Shivoham block (sales and app installs are measured apart)
# Second group. Stock of B0CFDWCYLQ was not verified when this was written.
TOP = [
    ("B0CFDWCYLQ", "पंचमुखी हनुमान जी की मूर्ति", "गाड़ी, घर या ऑफिस के लिए"),
    ("B0CPYHZLV5", "महादेव की कैनवास पेंटिंग", "Ritwika's, भूरा रंग"),
    ("B0DF5D9241", "राधा कृष्ण की पेंटिंग", "Nozvera, गोल सुनहरा फ्रेम"),
]
PICKS = [
    ("shiva", "घर की दीवार के लिए", "लेने से पहले दीवार की जगह नाप लें।", [
        ("B0CHWFS59C", "शिव जी की कैनवास पेंटिंग, CR-273", "लकड़ी के फ्रेम के साथ, 24x24 इंच"),
        ("B0CHWD6M18", "शिव जी की कैनवास पेंटिंग, CR-272", "लकड़ी के फ्रेम के साथ, 24x24 इंच"),
        ("B0DDY6MJGR", "ध्यान में शिव जी, कैनवास", "999STORE"),
        ("B07PNJGH6Q", "शिव महादेव की बड़ी कैनवास पेंटिंग", "Tamatina"),
        ("B0CHN76Y2H", "महादेव, मॉडर्न आर्ट कैनवास", "बिना फ्रेम, 27x15 इंच"),
    ]),
    ("car-idols", "गाड़ी के लिए", "डैशबोर्ड पर ऐसी जगह रखें जहाँ से सड़क साफ़ दिखे।", [
        ("B0F2SJKH5J", "हनुमान जी और गणेश जी", "डैशबोर्ड के लिए"),
        ("B08X3T1R7H", "शिव परिवार, टाँगने वाला", "गाड़ी के लिए"),
    ]),
    ("keychains", "हमेशा साथ रखने के लिए", "छोटी चीज़ें, तोहफ़े में भी अच्छी।", [
        ("B0D1R4P5JH", "महादेव कीचेन", "ब्रॉन्ज़ रंग"),
    ]),
    ("pooja", "रोज़ की पूजा के लिए", "रोज़ काम आने वाला सामान।", [
        ("B07BPGG972", "गणेश जी वाला पीतल का दीया", "घंटियों के साथ, टाँगने वाला"),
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
.ad{white-space:nowrap}
.go{flex:none;display:flex;align-items:center;min-height:44px;padding:0 16px;border-radius:22px;background:#f3b552;color:#1d1202;font-weight:700;font-size:15px}
.it:active .go{background:#ffd27a}
.ff-today .it{border-bottom:0;padding-bottom:4px}.wl{display:inline-flex;align-items:center;min-height:44px;font-size:15px;color:#ffd99a}
.ff-today li{border-bottom:1px solid #22324d}
summary{display:flex;align-items:center;min-height:48px;cursor:pointer;color:#ffd99a;font-size:16px}
.appcard{display:flex;gap:16px;align-items:center;margin-bottom:14px}.appcard img{flex:none;border-radius:16px}
.app p{margin:2px 0 0;color:#dbe3ef;font-size:16px}.app .wl{display:flex}
#one{scroll-margin-top:8px}#one li{scroll-margin-top:110px}
.big{display:inline-flex;align-items:center;min-height:50px;padding:0 22px;border-radius:25px;background:#eef1f6;color:#0b1626;font-weight:700;text-decoration:none}
.foot{padding:36px 20px 120px;color:#a9b7cc;font-size:14px}.foot a{display:inline-flex;align-items:center;min-height:44px;margin-right:18px}
#gs-consent{left:0!important;right:0!important;bottom:0!important;max-width:none!important;border-radius:0!important;padding:10px 16px calc(10px + env(safe-area-inset-bottom,0px))!important;font-size:13px!important}
@media (prefers-reduced-motion:reduce){html{scroll-behavior:auto}}
"""


JS = """addEventListener('load',function(){if(window.gsTrack)gsTrack('ig_landing_view',{placement:'ig'})});
document.addEventListener('click',function(v){var a=v.target.closest&&v.target.closest('[data-ig-cat]');if(a&&window.gsTrack)gsTrack('ig_category_click',{category:a.getAttribute('data-ig-cat'),placement:'ig'})});
(function(){var box=document.getElementById('one'),spot=null,li=null;
function show(){if(li){li.firstChild.setAttribute('data-placement',li.was);spot.parentNode.replaceChild(li,spot);li=null;box.hidden=true}
var m=/^#p-([A-Za-z0-9]{10})$/.exec(location.hash),x=m&&document.getElementById('p-'+m[1].toUpperCase());if(!x)return;
li=x;li.was=li.firstChild.getAttribute('data-placement');spot=document.createComment('');li.parentNode.replaceChild(spot,li);
li.firstChild.setAttribute('data-placement','ig-direct');box.querySelector('ul').appendChild(li);box.hidden=false;box.scrollIntoView()}
show();addEventListener('hashchange',show);addEventListener('load',function(){if(li)box.scrollIntoView()})})();"""


def e(s):
    return html.escape(str(s), quote=True)


def row(p, name, note, url, sid):
    k = e(p.get("asin") or "")
    go = "Amazon पर देखें" if re.match(r"https://www\.amazon\.in/", url) else "Wishlink पर देखें" if "wishlink.com/" in url else "स्टोर पर देखें"
    return (f'<li id="p-{k}"><a class="it" href="{e(url)}" target="_blank" rel="sponsored nofollow noopener" data-key="{k}" data-placement="ig-{sid}">'
            f'<span><b>{e(name)}</b><small>{e(note)}</small></span><span class="go">{go}</span></a></li>')


# Our own free app, after the reel products (owner, 31 Dec 2026).
FREE = ('<section id="free" class="app" aria-labelledby="h-free"><div class="appcard">'
        '<img src="/assets/ig/shivoham-icon.png" width="72" height="72" alt="शिवोहम ऐप का आइकन">'
        '<div><h2 id="h-free">शिवोहम ऐप</h2><p>महादेव के वॉलपेपर, सुविचार और श्लोक। हमारा अपना फ्री Android ऐप।</p></div></div>'
        f'<a class="big" href="{e(APP)}" target="_blank" rel="noopener" data-placement="ig-app">Google Play पर खोलें</a>'
        f'<a class="wl" href="{e(WALLPAPERS)}" target="_blank" rel="noopener" data-ig-cat="free-wallpaper">बिना ऐप के 12 वॉलपेपर देखें</a></section>')


# Our Telegram channel (owner, 31 Dec 2026: bring people from our own pages to @goingsocial). Below the reel products, so the sales test stays readable.
JOIN = ('<section id="telegram" class="app" aria-labelledby="h-tg"><h2 id="h-tg">Telegram पर जुड़िए</h2>'
        '<p>रोज़ एक फ्री महादेव वॉलपेपर और चुना हुआ सामान। जुड़ना फ्री है, जब चाहें छोड़ दें।</p>'
        '<a class="big" style="margin-top:14px" href="https://t.me/goingsocial" target="_blank" rel="noopener" data-placement="ig-telegram" data-ig-cat="telegram">@goingsocial से जुड़ें</a></section>')


# A reel or story sticker can point at one product: /ig.html#p-<ASIN>. That product then moves to the top of the page.
ONE = ('<section id="one" aria-labelledby="h-one" hidden><h2 id="h-one">रील वाली चीज़</h2>'
       '<p class="sub">फोटो, कीमत और स्टॉक स्टोर पर देखें। <span class="ad">#ad · affiliate link</span></p><ul></ul></section>')


def render(products, sections, featured, url_for):
    """products: catalogue; sections: build_site.ig_sections(); featured: [(product, wishlink url, Hindi label)]; url_for(p): tagged link."""
    by = {str(p.get("asin", "")).upper(): p for p in products if p.get("asin")}
    reel = [(by[a], n, d) for a, n, d in REEL if a in by]
    more_top = [(by[a], n, d) for a, n, d in TOP if a in by]
    placed = {p["asin"] for p, _, _ in reel + more_top}
    featured = [f for f in featured if f[0]["asin"] not in placed]
    top = placed | {p["asin"] for p, _, _ in featured}

    def group(items, sid):
        return f'<ul>{"".join(row(p, n, d, url_for(p), sid) for p, n, d in items)}</ul>'
    lead = tail = ""
    if reel:
        lead = ('<section id="reel" aria-labelledby="h-reel"><h2 id="h-reel">रील वाला सामान</h2>'
                '<p class="sub">फोटो, कीमत और स्टॉक स्टोर पर देखें। <span class="ad">#ad · affiliate link</span></p>'
                f'{group(reel[:BEFORE_APP], "reel")}</section>')
        if reel[BEFORE_APP:]:
            tail = ('<section aria-labelledby="h-reel2"><h2 id="h-reel2">रील का और सामान</h2>'
                    f'<p class="sub"><span class="ad">#ad · affiliate link</span></p>{group(reel[BEFORE_APP:], "reel")}</section>')
    if more_top:
        tail += ('<section id="top" aria-labelledby="h-top"><h2 id="h-top">और चुनी हुई चीज़ें</h2>'
                 f'<p class="sub"><span class="ad">#ad · affiliate link</span></p>{group(more_top, "top")}</section>')
    today = ""
    if featured:
        lis = "".join(row(p, label, "रील से जुड़ी चीज़", url_for(p), "today").replace("</li>", "")
                      + ("" if wl == url_for(p) else f'<a class="wl" href="{e(wl)}" data-key="{e(p["asin"])}" data-placement="ig-today" target="_blank" rel="sponsored nofollow noopener">Wishlink पर देखें</a>') + "</li>"
                      for p, wl, label in featured)
        today = ('<section class="ff-today" aria-labelledby="h-ff-today"><h2 id="h-ff-today">आज की कथा से जुड़ी चीज़</h2>'
                 f'<p class="sub">फोटो और आज की कीमत स्टोर पर दिखेगी। #ad · affiliate link</p><ul>{lis}</ul></section>')
    blocks, jump = [], []
    rest = {sid: items for sid, _, items in sections}
    for sid, title, sub, picks in PICKS:
        chosen = [(by[a], n, t) for a, n, t in picks if a in by and a not in top]
        used = {p["asin"] for p, _, _ in chosen} | top
        shiv = [p for p in rest.get(sid, []) if p.get("asin") not in used and re.search(r"shiv|mahadev|adiyogi|trishul|nataraja", p["title"], re.I)]
        if not chosen and not placed:   # only when none of our picks is left: never fill the page with unrelated items
            chosen, shiv = [(p, p["title"], "") for p in (shiv or [p for p in rest.get(sid, []) if p.get("asin") not in used])[:5]], []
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
<div><h1>भोलेनाथ की कथा</h1><p>चुना हुआ सामान और फ्री वॉलपेपर</p></div></div>
<nav class="jump" aria-label="चीज़ें">{"".join(jump)}</nav>
{ONE}
{lead}
{FREE}
{JOIN}
{tail}
{today}
{"".join(blocks)}{empty}
<div class="foot"><p>इस पेज के Amazon और Wishlink लिंक affiliate लिंक हैं। आपके खरीदने पर हमें कमीशन मिल सकता है, आपकी कीमत नहीं बढ़ती। सामान स्टोर बेचता है, हम नहीं।</p>
<p lang="en">As an Amazon Associate we earn from qualifying purchases.</p>
<a href="https://www.instagram.com/{HANDLE}/" rel="noopener">Instagram</a><a href="/privacy.html">Privacy</a><a href="/affiliate-disclosure.html">Affiliate disclosure</a></div>
</main>
<script>{JS}</script>
</body>
</html>
"""
