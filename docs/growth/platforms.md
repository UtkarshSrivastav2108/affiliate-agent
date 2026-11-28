# Platform facts (checked 29 Nov 2026 against official docs)

Every claim below comes from the official page linked. Where official pages disagree or were silent, it says so.

## Instagram (Instagram Platform, Content Publishing)
- **Publishing flow:** create a container on `/<IG_ID>/media`, then publish it with `/<IG_ID>/media_publish`. The `media_type` parameter accepts `CAROUSEL`, `REELS` or `STORIES`. Carousels take up to 10 children, and Reels cannot go inside a carousel. Sources: [Content Publishing](https://developers.facebook.com/documentation/instagram-platform/content-publishing), [IG User Media](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media).
- **Stories:** "Content Publishing is available to all Instagram Professional accounts, except Stories, which are only available to business accounts." Link, poll and location stickers are not supported. Source: [Publish Content](https://developers.facebook.com/docs/instagram-platform/content-publishing/).
- **Rate limit (sources conflict):** the current guide says 100 API-published posts per moving 24 hours, while the `media_publish` and `content_publishing_limit` references still say 50. Our adapter reads the live quota from `content_publishing_limit` and caps itself at 2 posts per day. Separately, an account can create at most 400 containers per 24 hours, and unpublished containers expire after 24 hours. Source: [IG User Content Publishing Limit](https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/content_publishing_limit).
- **Permissions:**
  - Facebook Login flow: `instagram_basic`, `instagram_content_publish`, plus `pages_read_engagement` and `pages_show_list`.
  - Instagram Login flow: `instagram_business_content_publish`.
- **Media:** must be at a public URL that Meta can fetch. JPEG is the image format for Instagram feed images. Our pins are PNG, so `meta_publish.py prepare-media` converts them to JPEG. *Check the JPEG-only rule against the live IG User Media reference before going live.*
- **Insights:**
  - Facebook Login needs `instagram_basic`, `instagram_manage_insights` and `pages_read_engagement`.
  - `plays` and media `impressions` are deprecated; `views` replaces them, and `reach` remains.
  - Sources: [Instagram Media Insights](https://developers.facebook.com/documentation/instagram-platform/reference/instagram-media/insights), [Changelog](https://developers.facebook.com/documentation/instagram-platform/changelog/).

## Facebook Page
- **Posting:** photos go through `POST /<PAGE_ID>/photos` and videos through `/<PAGE_ID>/videos`, using a Page access token with `pages_manage_posts`.
- **Geo targeting:** the Pages Posts docs allow `targeting.geo_locations`, a hard limit on who can view the post, or `feed_targeting.geo_locations`, which is only a preference. Neither guarantees reach; organic posts cannot be guaranteed to reach a city. Instagram has no organic geo targeting.
- Sources: [Pages API Posts](https://developers.facebook.com/documentation/pages-api/posts), [Post reference v26.0](https://developers.facebook.com/docs/graph-api/reference/pagepost/).

## App mode / App Review
- **No App Review needed for our own accounts:** "If your app will only be used by app users who have a role on the app itself, App Review is not required." Development-mode apps "can only be used by users who have a role on the app". So publishing to our own Page and Instagram as the app's admin works without App Review.
- **When App Review would be needed:** only to serve accounts whose owners have no role on the app.
- Sources: [App Modes](https://developers.facebook.com/documentation/development/build-and-test/app-modes), [Access Levels](https://developers.facebook.com/docs/graph-api/overview/access-levels).

## WhatsApp
- **Cloud API:** messages individual users who opted in. No official Channels publishing endpoint was found. The only Channels API we found is read-only research access through the Meta Content Library ([WhatsApp channel updates](https://developers.facebook.com/docs/content-library-and-api/content-library-api/guides/wa-channel-update)). **Conclusion: posting to a Channel stays manual.** `whatsapp_messages.py` prepares the text for the owner to paste.
- **Pricing:** per delivered message since 1 July 2025, varying by category and the recipient's country code. India's marketing rate changed on 1 January 2026 and again in April 2026. Read the current INR rate from Meta's rate card before using it. Source: [Pricing](https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing). This module does not send WhatsApp messages.

## IndexNow / Bing
- **IndexNow:** put a UTF-8 key file at the site root (or pass `keyLocation`), then POST `host`, `key`, `keyLocation` and `urlList` to `https://api.indexnow.org/indexnow`. HTTP 200 or 202 means accepted; 429 means retry later. Sources: [Bing IndexNow get started](https://www.bing.com/indexnow/getstarted), [indexnow.org FAQ](https://www.indexnow.org/faq).
- **Bing URL Submission API:** batches of up to 500 URLs, with a key from Webmaster Tools → Settings → API Access. Bing's November 2025 blog post recommends IndexNow as the primary method, so we use IndexNow and don't build the older API. Sources: [Getting access](https://learn.microsoft.com/en-us/bingwebmaster/getting-access), [Bing blog](https://blogs.bing.com/webmaster/september-2021/Access-to-Instant-Indexing-%C2%A0Bing%C2%A0URL-submission-API).

## Google Discover
- **Large images:** Discover images should be at least 1200 px wide with more than 300,000 pixels. Large previews are enabled by the `max-image-preview:large` robots meta tag, or by AMP.
- **Thumbnail choice:** `og:image` and schema.org markup influence which image is used. Avoid logos and text-heavy images.
- **No guarantees:** Discover traffic cannot be guaranteed.
- Sources: [Get on Discover](https://developers.google.com/search/docs/appearance/google-discover), [Robots meta tag](https://developers.google.com/search/docs/crawling-indexing/robots-meta-tag).

## Email providers (newsletter; to be wired by the website work)
Free tiers, per vendor pages and comparisons. **Check each provider's own pricing page on the day you sign up**, because the comparison sources disagree:
- **MailerLite:** 250 subscribers and 2,500 emails per month ([pricing](https://www.mailerlite.com/pricing)).
- **Brevo:** 300 emails per day and up to 100,000 contacts.
- **Kit:** up to 10,000 subscribers.

All three support double opt-in.
