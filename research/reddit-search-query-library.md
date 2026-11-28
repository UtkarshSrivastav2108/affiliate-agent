# Reddit and forum search query library

Compiled 29 Nov 2026. 230 queries in 12 groups. These queries are for **manual** searching in a normal browser. Don't script them: no automated Google scraping, no Reddit `.json`.

## How to use (5 minutes)
1. **Google:** paste a query, then click Tools → Any time → **Past week**, or append `&tbs=qdr:w` (past day: `qdr:d`, past month: `qdr:m`) to the results URL. `after:2026-11-01` also narrows by date. Google documents `site:`; `after:` is widely used but I did not verify it on a Google page.
2. **Reddit search** (reddit.com/search, or a subreddit's search box): set Sort = **New** and Time = **Past week**. Common operators: `subreddit:NAME`, `title:word`, `selftext:word`, `flair:NAME`, `site:domain`, `author:NAME`, plus `AND`, `OR`, `NOT` and quotes. These are taken from commonly published guides; Reddit's help page could not be checked from here, so confirm on reddit.com.
3. **Swap placeholders:** `₹X` → 500, 1000, 2000, 3000, 5000, 10000; `$X` → 25, 50, 100. `[city]` → bangalore, mumbai, delhi, pune, hyderabad, chennai, kolkata, gurgaon, noida.
4. Pick queries in this order: devotional and décor first, then car (pays 3.78%), then kitchen. Skip audio under ₹3,000 (Amazon.in pays 0% there).
5. Log every thread you open in `research/reddit-outreach-log.md`, even ones you skip.

Notation: **G** = Google syntax, **R** = Reddit search syntax.

## 1. Devotional: Shiva art, idols, mandir (highest priority)
- G `site:reddit.com shiva painting living room suggest`
- G `site:reddit.com "shiva painting" OR "mahadev painting" where to buy india`
- G `site:reddit.com adiyogi statue home OR car dashboard`
- G `site:reddit.com "brass idol" india genuine OR fake`
- G `site:reddit.com "pooja room" small apartment ideas`
- G `site:reddit.com mandir wooden OR marble OR "wall mounted" which`
- G `site:reddit.com "shivling" home material brass OR narmadeshwar OR parad`
- G `site:reddit.com nataraja idol home OK`
- G `site:reddit.com "ganesha idol" gift housewarming`
- G `site:reddit.com "lakshmi ganesh" idol diwali which one`
- G `site:reddit.com brass diya OR "akhand diya" recommend`
- G `site:reddit.com "puja thali" OR "pooja thali" set gift`
- G `site:reddit.com rudraksha mala genuine where to buy`
- G `site:reddit.com tanjore painting OR "kerala mural" buy online`
- G `site:reddit.com "spiritual wall art" hindu india`
- G `site:reddit.com/r/hinduism murti "where to buy"`
- G `site:reddit.com/r/hinduism "pooja room" OR "puja room" tips`
- G `site:reddit.com/r/hinduism idol placement home direction`
- G `site:reddit.com/r/Shaivism shiva art OR painting home`
- G `site:reddit.com/r/hinduism "can I keep" idol bedroom OR living room`
- G `site:reddit.com/r/NRI puja items send india OR gift`
- G `site:reddit.com/r/HelpMeFind "lord shiva" OR "shiva statue"`
- R `subreddit:hinduism murti buy`
- R `subreddit:hinduism title:mandir`
- R `subreddit:Shaivism lingam home`
- R `subreddit:IndianHomeDecor pooja OR mandir OR temple`
- R `subreddit:IndianHomeDecor shiva OR ganesha OR buddha`
- R `"pooja room" design small flat`
- R `title:"which idol" home`
- R `brass idol cleaning tarnish`

## 2. Home décor, India
- G `site:reddit.com/r/IndianHomeDecor suggest wall art`
- G `site:reddit.com/r/IndianHomeDecor "rate my" living room`
- G `site:reddit.com india living room wall decor budget`
- G `site:reddit.com "wall art" india "under 2000" OR "under 5000"`
- G `site:reddit.com india rented flat decor ideas no drilling`
- G `site:reddit.com "canvas painting" india quality amazon OR flipkart`
- G `site:reddit.com india "wall clock" OR "wall shelf" recommend`
- G `site:reddit.com india curtains OR "cushion covers" where buy`
- G `site:reddit.com india "home decor" store online good quality`
- G `site:reddit.com india "first home" decor what to buy`
- G `site:reddit.com india "housewarming gift" ideas decor`
- G `site:reddit.com india "brass decor" OR "brass showpiece"`
- G `site:reddit.com india "jute rug" OR "dhurrie" recommend`
- G `site:reddit.com india "fairy lights" OR "string lights" balcony`
- G `site:reddit.com/r/DesignMyRoom india living room`
- G `site:reddit.com/r/DesignMyRoom "indian" wall behind sofa`
- G `site:reddit.com/r/bangalore home decor shop`
- G `site:reddit.com/r/mumbai home decor where buy`
- G `site:reddit.com/r/delhi "home decor" market OR online`
- R `subreddit:IndianHomeDecor title:suggest`
- R `subreddit:IndianHomeDecor painting OR canvas`
- R `subreddit:DesignMyRoom india`
- R `subreddit:HomeDecorating india`
- R `"living room" india wall art help`
- R `"above sofa" painting size`

## 3. Home and kitchen, India
- G `site:reddit.com india kitchen essentials new home list`
- G `site:reddit.com india "first job" moving out kitchen what to buy`
- G `site:reddit.com india "pressure cooker" hawkins OR prestige which`
- G `site:reddit.com india "mixer grinder" recommend`
- G `site:reddit.com india "air fryer" worth it recommend`
- G `site:reddit.com india chimney 60cm OR 90cm OR filterless`
- G `site:reddit.com india "induction cooktop" recommend`
- G `site:reddit.com india "water purifier" RO OR UV TDS`
- G `site:reddit.com india "cast iron" tawa OR kadai brand`
- G `site:reddit.com india "stainless steel" cookware brand triply`
- G `site:reddit.com india "non stick" pan safe brand`
- G `site:reddit.com india "kitchen storage" OR "spice rack" ideas`
- G `site:reddit.com india "lunch box" OR "steel bottle" recommend`
- G `site:reddit.com india "electric kettle" safe brand`
- G `site:reddit.com india "gas stove" glass OR steel`
- G `site:reddit.com/r/IndianFood "which brand" cooker OR tawa OR kadai`
- G `site:reddit.com/r/IndianFood "kitchen tools" essentials`
- G `site:reddit.com/r/Cooking indian kitchen essentials`
- G `site:reddit.com/r/BuyItForLife india cookware OR pressure cooker`
- G `site:techenclave.com suggest mixer OR chimney OR "air fryer" OR purifier`
- R `subreddit:IndianFood title:cooker`
- R `subreddit:IndiaShopping kitchen`
- R `subreddit:BuyItForLife "pressure cooker" india`
- R `"triply" cookware india`
- R `"kitchen essentials" india bachelor`

## 4. Car accessories, India
- G `site:reddit.com/r/CarsIndia dashcam recommend`
- G `site:reddit.com/r/CarsIndia "tyre inflator" OR "air compressor"`
- G `site:reddit.com/r/CarsIndia "seat covers" OR "floor mats" brand`
- G `site:reddit.com/r/CarsIndia "must have" accessories new car`
- G `site:reddit.com/r/CarsIndia "car perfume" OR "air freshener"`
- G `site:reddit.com/r/CarsIndia "phone holder" OR "mobile mount"`
- G `site:reddit.com/r/CarsIndia "car vacuum" OR "vacuum cleaner"`
- G `site:reddit.com/r/CarsIndia "sun shade" OR "sunshade" OR "window shade"`
- G `site:reddit.com/r/CarsIndia "jump starter" OR "jumper cable"`
- G `site:reddit.com/r/CarsIndia "car wash" shampoo OR microfiber`
- G `site:reddit.com/r/CarsIndia "dealer accessories" overpriced`
- G `site:reddit.com/r/CarsIndia "car cover" worth it`
- G `site:reddit.com/r/CarsIndia "TPMS" recommend`
- G `site:reddit.com/r/CarsIndia "first car" accessories budget`
- G `site:reddit.com india dashcam capacitor OR "starvis 2"`
- G `site:reddit.com/r/AutoDetailing india`
- G `site:reddit.com/r/Dashcam india heat capacitor`
- G `site:team-bhp.com "must have" accessories 2026`
- G `site:team-bhp.com regret accessories "never buy again"`
- G `site:techenclave.com dashcam OR inflator OR "car vacuum"`
- R `subreddit:CarsIndia dashcam`
- R `subreddit:CarsIndia title:accessories`
- R `subreddit:CarsIndia inflator`
- R `subreddit:CarsIndia "car care"`
- R `subreddit:IndianBikes tyre inflator`

## 5. Grooming, India
- G `site:reddit.com india trimmer recommend beard`
- G `site:reddit.com india "oneblade" worth it`
- G `site:reddit.com india "body trimmer" OR "grooming kit"`
- G `site:reddit.com india "hair dryer" men OR women recommend`
- G `site:reddit.com/r/IndianSkincareAddicts men routine budget`
- G `site:reddit.com/r/IndianSkincareAddicts sunscreen men`
- G `site:reddit.com india "electric shaver" OR "safety razor"`
- G `site:reddit.com india "nose trimmer" brand`
- G `site:techenclave.com trimmer suggest`
- R `subreddit:IndianSkincareAddicts title:men`
- R `subreddit:IndiaShopping trimmer`
- R `trimmer india "under 2000"`
- R `"grooming kit" gift india`
- R `subreddit:IndianSkincareAddicts "face wash" men oily`
- R `subreddit:beards india trimmer`

## 6. Electronics (only where Amazon.in pays: smartwatches, power banks, audio at or above ₹3,000 MRP)
- G `site:reddit.com/r/GadgetsIndia smartwatch under ₹X`
- G `site:reddit.com/r/GadgetsIndia "power bank" recommend`
- G `site:reddit.com/r/IndiaTech smartwatch OR fitness band suggest`
- G `site:reddit.com india "power bank" 20000mAh safe brand`
- G `site:reddit.com india earbuds "under 5000" OR "under 8000"`
- G `site:reddit.com india ANC headphones "under 10000"`
- G `site:reddit.com india "smart plug" OR "smart bulb" recommend`
- G `site:reddit.com india "bluetooth speaker" "under 5000"`
- G `site:reddit.com india "gift for dad" gadget`
- R `subreddit:GadgetsIndia smartwatch`
- R `subreddit:GadgetsIndia "power bank"`
- R `subreddit:IndiaTech title:suggest smartwatch`
- R `subreddit:IndianGaming headphones "under 5k"`
- R `"power bank" india flight safe`
- R `subreddit:IndiaTech "smart home"`

## 7. Gifting and festive
- G `site:reddit.com india gift ideas parents anniversary`
- G `site:reddit.com india "housewarming gift"`
- G `site:reddit.com india diwali gift corporate OR employees`
- G `site:reddit.com india "gift for mom" OR "gift for mother"`
- G `site:reddit.com india "gift for dad" under ₹X`
- G `site:reddit.com india "rakhi gift" sister`
- G `site:reddit.com india "wedding gift" couple ideas`
- G `site:reddit.com india "secret santa" under 500 OR 1000`
- G `site:reddit.com india "gift for car lover"`
- G `site:reddit.com india spiritual gift OR religious gift`
- G `site:reddit.com/r/NRI gift parents india online delivery`
- G `site:reddit.com/r/NRI diwali send india`
- G `site:reddit.com india "griha pravesh" gift`
- G `site:reddit.com india "karwa chauth" OR "dhanteras" what to buy`
- G `site:reddit.com india "new year gift" office`
- R `subreddit:india title:gift`
- R `subreddit:AskIndia gift parents`
- R `subreddit:NRI gift`
- R `"housewarming" india gift idea`
- R `"diwali gift" ideas`

## 8. Deals, fake discounts, bank offers (calculator and fake-discount guide; link the tools only, never affiliate links, and only where allowed)
- G `site:reddit.com india "fake discount" OR "inflated MRP" sale`
- G `site:reddit.com india "big billion" OR "great indian festival" scam OR fake`
- G `site:reddit.com india "price increased before sale"`
- G `site:reddit.com india "bank offer" "instant discount" how calculated`
- G `site:reddit.com india "no cost EMI" hidden cost`
- G `site:reddit.com india "price history" tracker amazon flipkart`
- G `site:reddit.com/r/CreditCardsIndia "instant discount" sale`
- G `site:reddit.com/r/CreditCardsIndia "best card" amazon sale`
- G `site:reddit.com/r/IndiaShopping fake sale`
- G `site:reddit.com/r/india "MRP" scam online`
- R `subreddit:CreditCardsIndia "bank offer"`
- R `subreddit:IndiaTech "fake discount"`
- R `"no cost emi" india`
- R `"price drop" india sale fake`
- R `subreddit:india "great indian festival"`

## 9. Regret and avoid
- G `site:reddit.com india "worst purchase" OR "waste of money" amazon`
- G `site:reddit.com india "regret buying"`
- G `site:reddit.com/r/CarsIndia "waste of money" accessory`
- G `site:reddit.com india "air fryer" regret OR useless`
- G `site:reddit.com india "chimney" regret OR "not worth"`
- G `site:reddit.com india "fake brass" OR "brass plated" disappointed`
- G `site:reddit.com india canvas painting "poor quality" online`
- G `site:reddit.com india "don't buy" kitchen`
- G `site:reddit.com india "best purchase" home 2026`
- G `site:team-bhp.com "bought once" accessories never again`
- R `subreddit:IndiaShopping regret`
- R `subreddit:CarsIndia title:regret`
- R `"worst purchase" india`
- R `"waste of money" india amazon`
- R `"best purchase" india 2026`

## 10. Comparisons and alternatives
- G `site:reddit.com india hawkins vs prestige`
- G `site:reddit.com india philips vs "havells" trimmer`
- G `site:reddit.com india "70mai" vs "qubo" OR "ddpai"`
- G `site:reddit.com india wooden vs marble mandir`
- G `site:reddit.com india canvas vs "framed print"`
- G `site:reddit.com india "brass vs" idol OR diya`
- G `site:reddit.com india "glass top vs steel" gas stove`
- G `site:reddit.com india RO vs UV purifier`
- G `site:reddit.com india "alternative to" amazon decor OR "cheaper alternative"`
- G `site:reddit.com india meesho vs amazon quality`
- R `subreddit:CarsIndia "vs" dashcam`
- R `subreddit:IndianFood hawkins prestige`
- R `title:"vs" india kitchen`
- R `subreddit:IndianHomeDecor "vs"`
- R `"alternative" india brand cheaper`

## 11. Global and NRI (research only, no link unless the delivery address is in India)
- G `site:reddit.com best "cast iron" skillet $X`
- G `site:reddit.com/r/BuyItForLife kitchen knife OR cookware`
- G `site:reddit.com/r/AutoDetailing beginner kit $X`
- G `site:reddit.com/r/Dashcam best "under $X"`
- G `site:reddit.com/r/DesignMyRoom wall art above couch`
- G `site:reddit.com/r/malelivingspace wall art cheap`
- G `site:reddit.com/r/gifts "indian" OR "hindu" gift`
- G `site:reddit.com/r/ABCDesis home decor indian`
- G `site:reddit.com hindu altar home US OR UK apartment`
- G `site:reddit.com "ganesha statue" buy US OR UK OR canada`
- G `site:reddit.com/r/NRI "amazon.in" order from abroad card`
- G `site:reddit.com/r/NRI gifts "delivered in india"`
- R `subreddit:BuyItForLife "cast iron"`
- R `subreddit:AutoDetailing beginner`
- R `subreddit:ABCDesis mandir`

## 12. Other forums (India)
- G `site:team-bhp.com dashcam thread 2026`
- G `site:team-bhp.com "car care" products routine`
- G `site:team-bhp.com "seat covers" recommendation`
- G `site:techenclave.com "home tech" suggest 2026`
- G `site:techenclave.com "under 5k" suggest`
- G `site:quora.com shiva idol OR painting home`
- G `site:quora.com pooja mandir apartment`
- G `site:quora.com "wall decor" india`
- G `site:quora.com "car accessories" india`
- G `site:quora.com "kitchen essentials" india`
- G `site:desidime.com discussions suggest`
- G `site:houzz.com discussions art above sofa`
- G `site:hinduism.stackexchange.com murti home`
- G `site:quora.com "housewarming gift" india`
- G `site:quora.com "diwali decoration" online store`
