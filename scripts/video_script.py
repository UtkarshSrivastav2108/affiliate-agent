#!/usr/bin/env python3
"""Deterministic Hindi/English video scripts built only from product facts (no AI, no invented claims).

Facts used: the product TYPE detected from the product's own title/category (mapped to a fixed Hindi/English
noun and a fixed "why people buy it" phrase), up to two features that appear in the product's own title (fixed
FEATURES list, written as number-free Hindi), the store name, whether the visual is the exact product or a similar
one, and the platform CTA. Never used: prices, ratings, reviews, discounts, numbers or free text from the title.
A product whose type cannot be recognised is skipped (insufficient facts) instead of guessing.
"""
import re

import gs_common as gs

# Advertising label (owner, 30 Nov 2026: no "commission" sentence anywhere, never spoken). A short on-screen "#ad"
# for the whole video + in the description is the minimum that keeps the Amazon Associates account and the Indian
# ad-disclosure rules (ASCI/CCPA: "Ad" label on the video) satisfied; removing it entirely risks the account.
DISCLOSURE = {"hi": "#ad", "en": "#ad"}
SIMILAR = {"hi": "मिलता-जुलता उत्पाद", "en": "Similar product shown"}
TELEGRAM_HANDLE = "@goingsocial"
CTA = {
    "hi": {
        "youtube_profile": "उत्पाद देखने के लिए चैनल के प्रोफाइल पर दिए गए लिंक पर जाएं",
        "youtube_fallback": "उत्पाद देखने के लिए Telegram पर @goingsocial खोजें",
        "instagram": "उत्पाद देखने के लिए प्रोफाइल में दिए गए लिंक पर जाएं",
        "telegram": "उत्पाद देखने के लिए नीचे दिए गए बटन पर क्लिक करें",
        "website": "उत्पाद देखने के लिए नीचे दिए गए बटन पर क्लिक करें",
    },
    "en": {
        "youtube_profile": "Tap the link on our channel profile to see the product",
        "youtube_fallback": "Search @goingsocial on Telegram to see the product",
        "instagram": "Tap the link in our profile to see the product",
        "telegram": "Tap the button below to see the product",
        "website": "Tap the button below to see the product",
    },
}
# Spoken forms where the on-screen text has Latin words the Hindi voice would mispronounce.
SPOKEN = {"Telegram": "टेलीग्राम", "@goingsocial": "गोइंग सोशल"}
LATIN_OK = {"Telegram", "@goingsocial", "Amazon", "Flipkart", "Meesho"}  # names that may stay in Latin script
STORE = {"amazon": ("अमेज़न", "Amazon"), "flipkart": ("फ्लिपकार्ट", "Flipkart"), "meesho": ("मीशो", "Meesho"),
         "wishlink": ("अमेज़न", "Amazon")}

# Product types: (title/category triggers, Hindi noun, English noun, Openverse query, core keywords, extra tag keywords).
# Order matters (specific before generic); "a+b" means both words must be in the title. Core keywords must appear in an Openverse result's TITLE; tags must
# contain a core or extra keyword (relevance check).
TYPES = [
    (("smart watch", "smartwatch"), "स्मार्ट वॉच", "smart watch", "smartwatch", {"smartwatch", "smart watch"}, {"watch", "wearable"}),
    (("power bank",), "पावर बैंक", "power bank", "power bank", {"power bank", "powerbank"}, {"battery", "charger"}),
    (("bluetooth speaker", "speaker"), "ब्लूटूथ स्पीकर", "Bluetooth speaker", "bluetooth speaker", {"speaker"}, {"bluetooth", "audio", "music"}),
    (("keyboard",), "कीबोर्ड और माउस", "keyboard and mouse", "wireless keyboard mouse", {"keyboard"}, {"mouse", "computer"}),
    (("charging cable", "type c to c", "cable"), "चार्जिंग केबल", "charging cable", "usb cable", {"cable", "usb"}, {"charger", "usb-c", "connector"}),
    (("kettle",), "इलेक्ट्रिक केतली", "electric kettle", "electric kettle", {"kettle"}, {"kitchen", "appliance", "water"}),
    (("mixer grinder", "mixer"), "मिक्सर ग्राइंडर", "mixer grinder", "mixer grinder", {"mixer", "blender", "grinder"}, {"kitchen", "appliance"}),
    (("led bulb", "light bulb", "bulb"), "एलईडी बल्ब", "LED bulb", "led light bulb", {"bulb", "lightbulb"}, {"led", "light", "lamp"}),
    (("storage container", "canister"), "किचन स्टोरेज डिब्बे", "kitchen storage containers", "kitchen storage containers",
     {"container", "containers", "canister", "jar", "jars"}, {"kitchen", "storage", "food"}),
    (("chopper",), "सब्ज़ी चॉपर", "vegetable chopper", "vegetable chopper", {"chopper"}, {"kitchen", "vegetable"}),
    (("tiffin", "lunch box"), "टिफ़िन बॉक्स", "lunch box", "tiffin lunch box", {"tiffin", "lunchbox", "lunch box"}, {"food", "lunch", "steel"}),
    (("beard trimmer", "trimmer"), "ट्रिमर", "trimmer", "beard trimmer", {"trimmer"}, {"shaver", "grooming", "beard"}),
    (("hair dryer",), "हेयर ड्रायर", "hair dryer", "hair dryer", {"hair dryer", "hairdryer"}, {"dryer", "hair"}),
    (("room heater", "heater"), "रूम हीटर", "room heater", "room heater", {"heater"}, {"heating", "electric", "radiator"}),
    (("wall clock",), "दीवार घड़ी", "wall clock", "wall clock", {"clock"}, {"wall", "time"}),
    (("floating wall shel", "wall shel"), "दीवार की शेल्फ़", "wall shelves", "floating wall shelves", {"shelf", "shelves"}, {"wall", "wood", "interior"}),
    (("moon lamp", "moon night light", "moon crystal", "moon light"), "मून लैंप", "moon lamp", "moon lamp", {"moon lamp", "moon light"}, {"moon", "lamp", "light"}),
    (("shawl", "stole"), "शॉल", "shawl", "woolen shawl", {"shawl", "stole", "pashmina"}, {"scarf", "wool", "textile"}),
    (("tealight", "tea light", "candle holder", "diya"), "दीया स्टैंड", "tealight holder", "tealight candle holder",
     {"tealight", "tea light", "candle holder", "diya"}, {"candle", "light", "diwali"}),
    (("string light", "curtain light", "fairy light", "net mesh"), "सजावटी लाइट", "decorative string lights", "fairy string lights",
     {"fairy lights", "string lights", "christmas lights", "lights"}, {"light", "decoration", "led"}),
    (("agarbatti", "incense"), "अगरबत्ती", "incense sticks", "incense sticks", {"incense", "agarbatti"}, {"smoke", "puja", "temple", "fragrance"}),
    (("diffuser", "humidifier"), "अरोमा डिफ्यूज़र", "aroma diffuser", "aroma diffuser", {"diffuser", "humidifier"}, {"essential oil", "aroma", "mist"}),
    (("photo frame", "collage"), "फोटो फ्रेम", "photo frame", "photo frame wall", {"photo frame", "picture frame", "frame", "frames"}, {"wall", "photo", "picture"}),
    (("makeup kit",), "मेकअप किट", "makeup kit", "makeup kit", {"makeup", "cosmetics"}, {"beauty", "lipstick", "palette"}),
    (("dry fruit",), "ड्राई फ्रूट्स गिफ्ट", "dry fruits gift", "dry fruits", {"dry fruits", "nuts", "almonds", "cashew"}, {"food", "gift", "nut"}),
    (("keychain", "keyring", "key ring", "key chain"), "कीचेन", "keychain", "keychain", {"keychain", "keyring", "key chain", "key ring"}, {"key", "keys"}),
    (("rudraksha",), "रुद्राक्ष माला", "rudraksha mala", "rudraksha mala", {"rudraksha"}, {"beads", "mala", "prayer"}),
    (("elephant",), "हाथी शोपीस", "elephant showpiece", "elephant statue decor", {"elephant"}, {"statue", "figurine", "sculpture", "decor"}),
    (("buddha",), "बुद्ध मूर्ति", "Buddha statue", "buddha statue", {"buddha"}, {"statue", "sculpture", "figurine", "idol"}),
    (("shiva+idol", "shiva+statue", "mahadev+idol", "mahadev+statue"), "शिव जी की मूर्ति", "Lord Shiva idol", "shiva statue",
     {"shiva", "mahadev"}, {"statue", "idol", "sculpture", "murti", "deity"}),
    (("hanuman",), "हनुमान जी की मूर्ति", "Hanuman idol", "hanuman idol statue", {"hanuman"}, {"idol", "murti", "statue", "sculpture", "deity"}),
    (("ganesh", "ganesha"), "गणेश जी की मूर्ति", "Ganesha idol", "ganesha idol statue", {"ganesh", "ganesha", "ganapati"}, {"idol", "murti", "statue", "sculpture", "deity"}),
    (("radha krishna", "krishna"), "राधा कृष्ण की पेंटिंग", "Radha Krishna painting", "radha krishna painting", {"krishna"}, {"painting", "art", "radha", "artwork"}),
    (("nataraja",), "नटराज वॉल आर्ट", "Nataraja wall art", "nataraja", {"nataraja", "nataraj"}, {"shiva", "statue", "art", "bronze"}),
    (("trishul",), "त्रिशूल वॉल आर्ट", "trishul wall art", "trishul", {"trishul", "trident"}, {"shiva", "om", "art"}),
    (("shiva", "mahadev", "shiv "), "शिव जी की पेंटिंग", "Lord Shiva painting", "shiva painting", {"shiva", "shiv", "mahadev"},
     {"painting", "canvas", "art", "artwork", "hindu"}),
    (("figurine",), "सजावटी मूर्ति", "decorative figurine", "decorative figurine", {"figurine"}, {"statue", "decor", "sculpture"}),
    (("wall art",), "मेटल वॉल आर्ट", "metal wall art", "metal wall art", {"wall art"}, {"metal", "decor", "art"}),
    (("artificial plant",), "आर्टिफ़िशियल पौधे", "artificial plants", "artificial plants pot", {"artificial plant", "artificial plants", "plants"}, {"plant", "pot", "decor"}),
    (("artificial rose", "artificial flower", "baby's breath"), "आर्टिफ़िशियल फूल", "artificial flowers", "artificial flowers",
     {"artificial flowers", "artificial flower", "flowers", "roses"}, {"flower", "bouquet", "decor"}),
    (("vase",), "फूलदान", "flower vase", "ceramic flower vase", {"vase"}, {"ceramic", "flower", "pottery"}),
    (("cushion cover",), "कुशन कवर", "cushion covers", "cushion covers", {"cushion", "pillow"}, {"cover", "textile", "jute"}),
    (("table runner",), "टेबल रनर", "table runner", "table runner", {"table runner"}, {"table", "textile", "tablecloth"}),
    (("doormat",), "डोरमैट", "doormat", "coir doormat", {"doormat", "door mat"}, {"mat", "door", "welcome"}),
    (("sofa throw",), "सोफ़ा थ्रो", "sofa throw", "sofa throw blanket", {"throw", "blanket"}, {"sofa", "textile", "cotton"}),
    (("storage basket",), "स्टोरेज टोकरी", "storage baskets", "seagrass basket", {"basket", "baskets"}, {"storage", "woven", "seagrass"}),
    (("desk organi", "pen holder"), "डेस्क ऑर्गनाइज़र", "desk organiser", "wooden desk organizer", {"organizer", "organiser", "pen holder"}, {"desk", "wood", "office"}),
    (("scented candle",), "खुशबूदार मोमबत्तियां", "scented candles", "scented candles", {"candle", "candles"}, {"scented", "wax", "fragrance"}),
]
CATEGORY_FALLBACK = {"Shiva Paintings": "shiva painting", "Deity Paintings": "radha krishna painting"}  # by Openverse query


_PAINT = {"painting", "paintings", "canvas", "artwork", "poster", "print"}
_IDOL = {"idol", "murti", "figurine", "showpiece", "miniature", "handicraft"}  # product-scale words; "statue" is often a monument
# Form words: for subject-based types (a deity, an animal) the image must ALSO show the right kind of object,
# named in the result's TITLE (e.g. shiva + painting/canvas; hanuman + idol/murti/statue); tags are too noisy for this.
FORM = {"shiva painting": _PAINT, "radha krishna painting": _PAINT, "shiva statue": _IDOL, "hanuman idol statue": _IDOL,
        "ganesha idol statue": _IDOL, "buddha statue": _IDOL, "elephant statue decor": _IDOL | {"ornament"},
        "nataraja": _IDOL | {"bronze", "wall art"}, "trishul": {"trishul", "trident"}}


# Why someone buys this type (general use, never a quality or price claim). Keyed by TYPES query.
WHY = {
    "smartwatch": "समय, कदम और नोटिफ़िकेशन कलाई पर देखने के लिए", "power bank": "बाहर फ़ोन चार्ज करने के लिए",
    "bluetooth speaker": "गाने और बातें बिना तार के सुनने के लिए", "wireless keyboard mouse": "बिना तार के कंप्यूटर पर काम करने के लिए",
    "usb cable": "फ़ोन और दूसरे गैजेट चार्ज करने के लिए", "electric kettle": "पानी, चाय या कॉफ़ी जल्दी गर्म करने के लिए",
    "mixer grinder": "चटनी, मसाले और घोल पीसने के लिए", "led light bulb": "घर में रोशनी के लिए",
    "kitchen storage containers": "रसोई का सामान सलीके से रखने के लिए", "vegetable chopper": "सब्ज़ियां जल्दी काटने के लिए",
    "tiffin lunch box": "दफ़्तर या स्कूल में खाना ले जाने के लिए", "beard trimmer": "दाढ़ी घर पर ही सेट करने के लिए",
    "hair dryer": "नहाने के बाद बाल जल्दी सुखाने के लिए", "room heater": "सर्दियों में कमरा गर्म रखने के लिए",
    "wall clock": "दीवार पर समय देखने और सजावट के लिए", "floating wall shelves": "दीवार पर सामान और सजावट रखने के लिए",
    "moon lamp": "कमरे में हल्की सजावटी रोशनी के लिए", "woolen shawl": "सर्दियों में ओढ़ने के लिए",
    "tealight candle holder": "पूजा और त्योहार में दीये सजाने के लिए", "fairy string lights": "त्योहार और कमरे की सजावट के लिए",
    "incense sticks": "पूजा और घर में खुशबू के लिए", "aroma diffuser": "कमरे में खुशबू के लिए",
    "photo frame wall": "यादगार तस्वीरें दीवार पर सजाने के लिए", "makeup kit": "त्योहार और ख़ास मौक़ों पर तैयार होने के लिए",
    "dry fruits": "त्योहार पर तोहफ़ा देने के लिए", "keychain": "चाबियां संभालने और छोटे तोहफ़े के लिए",
    "rudraksha mala": "जाप और पूजा के लिए", "elephant statue decor": "घर की सजावट के लिए",
    "buddha statue": "घर में शांत सजावट के लिए", "shiva statue": "घर के मंदिर, दफ़्तर या कार के लिए",
    "hanuman idol statue": "घर के मंदिर या कार डैशबोर्ड के लिए", "ganesha idol statue": "घर के मंदिर या नई कार के लिए",
    "radha krishna painting": "घर की दीवार या पूजा स्थान के लिए", "nataraja": "दीवार की सजावट के लिए",
    "trishul": "घर की दीवार या पूजा स्थान के लिए", "shiva painting": "घर की दीवार या पूजा स्थान के लिए",
    "decorative figurine": "घर की सजावट के लिए", "metal wall art": "दीवार की सजावट के लिए",
    "artificial plants pot": "बिना देखभाल के हरियाली के लिए", "artificial flowers": "घर की सजावट के लिए",
    "ceramic flower vase": "फूल सजाने के लिए", "cushion covers": "सोफ़े और बिस्तर का लुक बदलने के लिए",
    "table runner": "डाइनिंग टेबल की सजावट के लिए", "coir doormat": "दरवाज़े पर पैर पोंछने के लिए",
    "sofa throw blanket": "सोफ़े पर ओढ़ने और सजावट के लिए", "seagrass basket": "सामान रखने और सजावट के लिए",
    "wooden desk organizer": "मेज़ का सामान सलीके से रखने के लिए", "scented candles": "कमरे में खुशबू और सजावट के लिए",
}
# Features: only words that appear in the product's OWN title (verified by the listing), as number-free Hindi.
# Order matters: the first two matches are used ("unframed" before "framed").
FEATURES = [
    (r"\bunframed\b", "बिना फ्रेम"), (r"\bframed\b|\bwith frame\b", "फ्रेम के साथ"), (r"\bcanvas\b", "कैनवास"),
    (r"gold[ -]?plated|24 ?k(t|arat)? gold", "सोने की परत"), (r"silver[ -]?plated|999 silver", "चांदी की परत"),
    (r"\bbrass\b", "पीतल"), (r"stainless steel|\bsteel\b", "स्टील"), (r"\bacrylic\b", "एक्रेलिक"),
    (r"\b(poly)?resin\b", "रेज़िन"), (r"\bwood(en)?\b", "लकड़ी"), (r"\bceramic\b", "सिरेमिक"), (r"\bglass\b", "कांच"),
    (r"\bcotton\b", "कॉटन"), (r"\bwool(en|len)?\b", "ऊनी"), (r"\bjute\b", "जूट"), (r"\bcoir\b", "नारियल रेशा"),
    (r"double[ -]sided", "दोनों तरफ़ से दिखने वाला"), (r"panchmukhi", "पंचमुखी रूप"), (r"fold(able|ing)", "फोल्ड होने वाला"),
    (r"hot (&|and) cold", "गर्म और ठंडी हवा"), (r"overheat", "ओवरहीट से सुरक्षा"), (r"cordless", "कॉर्डलेस"),
    (r"type[ -]?c|usb[ -]?c", "टाइप-सी चार्जिंग"), (r"led display", "एलईडी डिस्प्ले"), (r"rechargeable", "रिचार्ज होने वाला"),
    (r"remote", "रिमोट के साथ"), (r"battery[ -]operated", "बैटरी से चलने वाला"), (r"hand ?(made|crafted)", "हाथ से बना"),
    (r"dashboard", "कार डैशबोर्ड के लिए"),
]


# Appearance features describe how the exact product LOOKS (material, finish, frame, form). When the video shows a
# similar item instead of the exact product, saying them would contradict the picture (e.g. "silver plating" over a
# clay idol), so they are dropped for similar visuals; use/function features (charging, dashboard use) stay.
APPEARANCE = {"बिना फ्रेम", "फ्रेम के साथ", "कैनवास", "सोने की परत", "चांदी की परत", "पीतल", "स्टील", "एक्रेलिक", "रेज़िन",
              "लकड़ी", "सिरेमिक", "कांच", "कॉटन", "ऊनी", "जूट", "नारियल रेशा", "दोनों तरफ़ से दिखने वाला", "पंचमुखी रूप",
              "फोल्ड होने वाला", "हाथ से बना"}


def features_hi(p, limit=2):
    t = (p.get("title") or "").lower()
    out = []
    for rx, hi in FEATURES:
        if re.search(rx, t) and hi not in out:
            out.append(hi)
        if len(out) >= limit:
            break
    return out


def product_type(p):
    """(index, type tuple) from the product's own title/category, or (None, None) when unknown."""
    t = f" {p.get('title', '')} ".lower()
    for i, ty in enumerate(TYPES):
        if any(all(part in t for part in trig.split("+")) for trig in ty[0]):
            return i, ty
    q = CATEGORY_FALLBACK.get(p.get("category"))
    for i, ty in enumerate(TYPES):
        if q and ty[3] == q:
            return i, ty
    return None, None


def facts(p):
    """The only facts a script may use, or None when the product has too little verified information."""
    _, ty = product_type(p)
    store = p.get("store", "amazon")
    if not ty or store not in STORE or not gs.product_key(p) or p.get("_available") is False:
        return None
    return {"noun_hi": ty[1], "noun_en": ty[2], "store_hi": STORE[store][0], "store_en": STORE[store][1],
            "query": ty[3], "core": sorted(ty[4]), "extra": sorted(ty[5]), "form": sorted(FORM.get(ty[3], ())),
            "why_hi": WHY.get(ty[3], ""), "features_hi": features_hi(p)}


def cta_for(platform, lang, profile_confirmed=None):
    if platform == "youtube":
        if profile_confirmed is None:
            profile_confirmed = bool(gs.automation("youtube_profile_link_confirmed", False))
        return CTA[lang]["youtube_profile" if profile_confirmed else "youtube_fallback"]
    return CTA[lang][platform]


def spoken(text):
    for k, v in SPOKEN.items():
        text = text.replace(k, v)
    return text


def build(p, platform, lang, similar, profile_confirmed=None, features=True):
    """Script lines [{text, speech, kind}] from facts only: what it is -> why people buy it + up to two features
    from its own title -> where (CTA at lines[3]) -> disclosure. None when facts are insufficient.
    features=False drops the feature list (used when the voice-over would run past 25 s)."""
    f = facts(p)
    if not f:
        return None
    cta = cta_for(platform, lang, profile_confirmed)
    if lang == "hi":
        why = f"यह {f['why_hi']} लिया जाता है।" if f.get("why_hi") else f"आज की कीमत और पूरी जानकारी {f['store_hi']} पर देखें।"
        feats = [x for x in f.get("features_hi") or [] if x.replace(" के लिए", "") not in f.get("why_hi", "")]
        if similar:
            feats = [x for x in feats if x not in APPEARANCE]
        if features and feats:
            why += " खासियत: " + " और ".join(feats) + "।"
        lines = [(f"{f['noun_hi']} ढूंढ रहे हैं?", "hook"),
                 (f"स्क्रीन पर मिलता-जुलता उत्पाद है, असली {f['store_hi']} पर है।" if similar
                  else f"यह {f['noun_hi']} {f['store_hi']} पर उपलब्ध है।", "body"),
                 (why, "body"),
                 (cta + "।", "cta")]  # the ad label is on screen only (static overlay); it is never voiced
    else:
        lines = [(f"Looking for a {f['noun_en']}?", "hook"),
                 ("A similar product is shown on screen." if similar else f"This {f['noun_en']} is available on {f['store_en']}.", "body"),
                 (f"Check today's price and full details on {f['store_en']}.", "body"),
                 (cta + ".", "cta")]
    return [{"text": t, "speech": spoken(t) if lang == "hi" else t, "kind": k} for t, k in lines]


LATIN_WORD = re.compile(r"[A-Za-z@][A-Za-z0-9@'._-]*")
DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def validate_hindi(lines, extra_ok=()):
    """None if every line is Devanagari Hindi (Latin only for allowed names), else the reason.
    Rejects Roman-Hindi ("ye product dekho") and Latin-heavy text."""
    ok = LATIN_OK | set(extra_ok)
    for ln in lines:
        text = ln["text"] if isinstance(ln, dict) else ln
        bad = [w for w in LATIN_WORD.findall(text) if w.rstrip(".,!?।") not in ok]
        if bad:
            return f"Latin/Roman words in Hindi text: {' '.join(bad[:5])}"
        if not DEVANAGARI.search(text):
            return f"line has no Devanagari: {text[:40]}"
        if re.search(r"\d|₹|%", text):
            return f"numbers/prices are not allowed in scripts: {text[:40]}"
    return None

