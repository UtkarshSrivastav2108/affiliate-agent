# Meta (Instagram + Facebook) one-time setup

After this setup, the regional calendar can publish automatically to **your own** Page and Instagram account. Your own accounts don't need App Review, because you are the app's admin (see platforms.md).

1. **Instagram professional account:** Instagram app → Settings → Account type and tools → Switch to professional account. Choose **Business**; Stories through the API need Business, while Reels and posts also work on Creator.
2. **Link Instagram to the Facebook Page:** Meta Business Suite → Settings → Accounts → Instagram accounts → Connect (or Accounts Center). Confirm the IG account shows under the Going Social Page.
3. **Create a Meta app:** developers.facebook.com → My Apps → Create app → type **Business**. Add the products "Instagram" (Instagram API with Facebook Login) and "Facebook Login for Business". You are automatically the app admin.
4. **Put `META_APP_ID` and `META_APP_SECRET` in `.env` yourself.** Find them under App settings → Basic. Never paste them in chat.
5. **Generate a token in Graph API Explorer:**
   - Select your app → User Token.
   - Add these permissions: `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`, `instagram_basic`, `instagram_content_publish`, `instagram_manage_insights`.
   - Add `business_management` if the Page belongs to a Business portfolio.
   - Click Generate Access Token and approve it for the Going Social Page and Instagram.
6. **Run `python3 scripts/meta_oauth_setup.py`** and paste the token at the hidden prompt.
   - It exchanges the token for a long-lived token.
   - It lists your Pages; pick the Page, then confirm the shown Instagram @username.
   - It saves `META_PAGE_ID`, `META_IG_USER_ID` and `META_LONG_LIVED_TOKEN` to `.env`. That token is a Page token, and Page tokens obtained from a long-lived user token don't expire.
7. **Check:** `python3 scripts/meta_publish.py status` should show CONFIGURED.
8. **Media hosting:** the pipeline must copy `data/meta/media/*` to `deals-site/media/` before each deploy, so Meta can fetch the JPEG and MP4 files over HTTPS.
9. **Turn on publishing only when you want it:** set `ENABLE_META=1` and `META_PUBLISH=1`. Caps default to 2 posts per day per platform and a 14-day cooldown per product.

**Manual fallback:** `data/regional/calendar-<date>.json` holds captions per language plus image and video paths. Paste them in Meta Business Suite → Planner, which can also schedule Reels, posts and Stories.

## Still blocked or limited
- **Other people's accounts:** serving any account whose owner has no role on the app needs App Review and Advanced Access.
- **City reach:** organic posts can't target cities on Instagram. Facebook Page posts only support a visibility limit (`targeting.geo_locations`), which doesn't guarantee reach.
- **Ads:** paid city reach needs Meta Ads. `data/regional/ads-drafts-<date>.json` contains drafts only, with no budget set and no API calls.
- **WhatsApp Channels:** posting stays manual (no official publishing API).
