# Google Business Profile: not eligible (checked 29 Nov 2026)

**Decision: no profile was created and no GBP integration was built.** Going Social Deals is an online-only
affiliate website. It has no storefront and does not meet customers in person, so Google's rules make it
ineligible. Creating a profile anyway would mean an invented address or a misleading listing, which breaks
Google's rules and risks suspension.

## Google's rules (official sources)

- "To qualify for a Business Profile, a business must make in-person contact with customers during its stated
  hours." (https://support.google.com/business/answer/13763036)
- Ineligible: "Brands, organizations, artists, and other online-only businesses." Also "Lead generation agents
  or companies." (same page)
- Service-area business: "A business that visits or delivers to customers directly". An affiliate site does
  neither: Amazon and the other stores deliver. (https://support.google.com/business/answer/9157481)
- Virtual offices, P.O. boxes and co-working desks without staff and signage are not eligible.
  (https://support.google.com/business/answer/3038177)

The Business Profile APIs (Account Management, Business Information, Performance) only work on verified
locations, so an integration would have nothing to connect to.

## What we use instead (all legitimate, all free)

| Goal | Channel | Status |
|---|---|---|
| Search visibility and data | Google Search Console (site verified; API via `scripts/gsc_oauth_setup.py`) | Site verified; API connection is a one-time owner step |
| Brand entity for Google | `Organization` JSON-LD with `sameAs` links to the brand's own profiles (no LocalBusiness, no address) | `sameAs` has Telegram; other owned profiles are added once their URLs are confirmed |
| Analytics | GA4 through Google Tag Manager (GTM-W64LKZMV, Consent Mode v2) | Live |
| Video discovery | YouTube Shorts (daily, automated) | Live |
| Discover / News | Discover-friendly meta + large images | Live |

## When this would change

Only if the business opens a staffed physical place where customers visit (with signage), or starts visiting or
delivering to customers itself. Then re-check the rules and create one accurate profile.
