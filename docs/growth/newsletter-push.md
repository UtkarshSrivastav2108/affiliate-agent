# Email newsletter + browser push

Backend: `scripts/newsletter.py`, `scripts/push_notify.py`. Website pieces are staged in
`docs/growth/snippets/` (not yet wired into deals-site). Nothing sends until the owner switches it on.

## Provider choice (checked 29 Nov 2026)

| Provider | Free plan (official pages) | API campaign sending on free? | Verdict |
|---|---|---|---|
| **Brevo** | 300 email sends/day, up to 100,000 contacts, "Sent with Brevo" footer ([limits FAQ](https://help.brevo.com/hc/en-us/articles/208580669), [plans](https://help.brevo.com/hc/en-us/articles/208589409)) | Yes: `POST /v3/emailCampaigns` creates a draft, `POST /v3/emailCampaigns/{id}/sendNow` sends ([create](https://developers.brevo.com/reference/create-email-campaign), [send now](https://developers.brevo.com/reference/send-email-campaign-now)); auth header `api-key` | **Picked**: largest free list, API on free, double-opt-in forms, works for India |
| MailerLite | Pricing page currently shows 250 subscribers / 2,500 emails per month; older help pages say 500–1,000 ([pricing](https://www.mailerlite.com/pricing), [free plan FAQ](https://www.mailerlite.com/help/free-plan-update-faq)) | No: "email sending via the API … available on paid plans" | Rejected (no API sending on free) |
| Buttondown | Free for the first 100 subscribers ([pricing](https://buttondown.com/pricing), [docs](https://docs.buttondown.com/billing)); API free since 2025 ([update](https://buttondown.com/blog/2025-pricing-update)) | Yes | Fallback if Brevo doesn't suit; adapter interface (`create_draft/send_now/stats`) ready to add |

Brevo free sends 300/day: a weekly issue to up to 300 subscribers fits. Beyond that, a campaign reaches only 300
recipients that day (official FAQ) — switch to Starter or split. Not verified from Brevo's own page in this
session: the exact unsubscribe placeholder (`{{ unsubscribe }}` is used in our template; Brevo also adds its
footer) and the exact `globalStats` field names (parser tolerates missing fields) — check once in the Brevo
editor / API response after setup.

**Push: OneSignal web push** — free plan: unlimited web push subscribers, up to 10,000 subscribers per send;
the 2026 1,000-MAU cap applies to mobile push/in-app, not web push ([billing FAQ](https://documentation.onesignal.com/docs/en/billing-faq),
[free plan changes](https://onesignal.com/blog/whats-changing-on-onesignals-free-plan/),
[pricing explainer](https://onesignal.com/blog/understanding-onesignals-pricing)). API: `POST https://api.onesignal.com/notifications?c=push`,
REST API key in the `Authorization` header (`Key …`), tag `filters` or `included_segments`
([create message](https://documentation.onesignal.com/reference/create-message)).

## What runs automatically after setup

| Step | Switches | Behaviour |
|---|---|---|
| Newsletter build | `ENABLE_NEWSLETTER=1` | weekly (Sunday) by default (`data/newsletter/config.json`: daily/weekly); ≤6 verified products, max 2/category, not repeated within 28 days; skipped if <3 fresh products |
| Draft at Brevo | + Brevo creds | campaign created as DRAFT (owner can preview in Brevo) |
| Send | + `NEWSLETTER_SEND=1` | sends immediately after draft creation |
| Category issues | `category_issues: true` + `category_lists` | extra focused issue per category list (≥2 items) |
| Report | always | `python3 scripts/newsletter.py --report` → `data/newsletter/report-<date>.md` (delivered/opens/clicks/unsubscribes) |
| Push | `ENABLE_PUSH=1` + `PUSH_SEND=1` + OneSignal creds | ≤1/day (`PUSH_MAX_PER_DAY`), ≥20 h apart (`PUSH_MIN_HOURS`); verified PA-API price drops → active campaign → ≥2 new products in a category; each trigger once |

Every link: `utm_source=newsletter&utm_medium=email&utm_campaign=<date>&utm_content=<key>` or
`utm_source=push&utm_medium=web_push&utm_campaign=<kind>-<date>&utm_content=<key>`. No prices unless from
an authorized source (Amazon: PA-API only); otherwise "Prices change often…". Disclosure + contact line +
unsubscribe link in every email. Commissions are measured only from the Associates report.

## Owner one-time setup

Newsletter (Brevo):
1. Create a free Brevo account; verify a sender email (Senders & IPs) — use a dedicated address, not personal.
2. Contacts → Lists: create the main list (+ optional category lists).
3. Contacts → Forms: subscription form with **double opt-in ON**, list-selection field (categories), confirmation
   template; Share → copy the form action URL into `docs/growth/snippets/newsletter-signup.html`
   (I then wire it into the site footer/home).
4. SMTP & API → API keys → create key. In `.env`: `BREVO_API_KEY`, `NEWSLETTER_LIST_ID`, `NEWSLETTER_SENDER_EMAIL`,
   optional `NEWSLETTER_SENDER_NAME`, `NEWSLETTER_CONTACT_LINE` (a contact/postal line for anti-spam norms).
5. `ENABLE_NEWSLETTER=1` (drafts only); after previewing a draft, `NEWSLETTER_SEND=1`.

Push (OneSignal):
1. Free OneSignal account → New app → Web → Typical site, site URL `https://goingsocial-deals.netlify.app`,
   choose "custom code" (we ship our own soft prompt; disable OneSignal's auto-prompt).
2. Copy App ID into `push-optin.js` (public) and `.env` `ONESIGNAL_APP_ID`; REST API key → `.env` `ONESIGNAL_REST_API_KEY`.
3. I place `OneSignalSDKWorker.js` at the site root and the opt-in script on pages; privacy additions go into privacy.html.
4. `ENABLE_PUSH=1`, `PUSH_SEND=1`.

## Hooks for main (not wired by me)

daily_run step (e.g. after `telegram_queue`):
```python
def step_newsletter_push(state, ctx):
    a = run([PY, "scripts/newsletter.py"], check=False)
    b = run([PY, "scripts/push_notify.py"], check=False)
    run([PY, "scripts/newsletter.py", "--report"], check=False)
    return (a.strip().splitlines() or ["newsletter: no output"])[-1] + " | " + (b.strip().splitlines() or ["push: no output"])[-1]
```
Website (when the redesign is done): signup block from `snippets/newsletter-signup.html` (footer + homepage),
`snippets/push-optin.js` loaded deferred on all pages except privacy, `snippets/OneSignalSDKWorker.js` → `deals-site/`,
privacy text from `snippets/privacy-additions.md`. Track events: `newsletter_signup_submit`, `push_optin_shown/dismissed/subscribed`.
