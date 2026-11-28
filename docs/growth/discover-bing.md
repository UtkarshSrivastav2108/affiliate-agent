# Google Discover and Bing: checklist for Going Social Deals

Neither Google Discover nor Bing traffic can be guaranteed. These steps only make our pages eligible and easy to find.

## Website changes, for the website agent to implement
1. `<meta name="robots" content="max-image-preview:large">` on every indexable page: home, category pages, guides, trust pages, and product pages only if they are indexable.
2. `og:image` and `twitter:image` set to a large, meaningful image, at least **1200 px wide** with more than 300,000 pixels, on every page.
   - Our current tiles are 800×500 SVG and pins are 1000×1500 PNG. **Neither meets the 1200 px width.**
   - Generate a 1200×630 (or 1600×900) JPEG/PNG per guide or category (`deals-site/og/<page>.jpg`) without heavy text.
   - Use the logo only as a last fallback.
3. The same image in the Article JSON-LD (`image`) on guides.
4. Original guides with a visible author or "Going Social team" byline, a visible updated date, and the "how we pick" methodology linked. Do not refresh dates without real changes.
5. Sitemap `<lastmod>` reflects real content changes, so IndexNow only submits pages that actually changed.
6. Serve the IndexNow key file at the site root: copy `data/indexnow/<key>.txt` → `deals-site/<key>.txt` (key in `data/indexnow/state.json`).

## Bing
- Use IndexNow (`scripts/indexnow.py submit`) after each deploy. It covers Bing and the other IndexNow engines.
- One-time: in Bing Webmaster Tools, import the site from Google Search Console (fastest) or add it manually. Then submit `https://goingsocial-deals.netlify.app/sitemap.xml`.
- Google does not use IndexNow. Google reads the sitemap through Search Console, which is already verified.
