// deals-site/track.js: what a store click sends to dataLayer. Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
const SRC = readFileSync(new URL("../../deals-site/track.js", import.meta.url), "utf8");

function visit({ url, store = new Map(), consent = "granted", ig = false, referrer = "" }) {
  const u = new URL(url), dataLayer = [];
  let onClick;
  const window = { GS_ANALYTICS: { gtm: "GTM-X", host: "goingsocial-deals.netlify.app" }, gsConsent: consent, dataLayer };
  const document = { referrer, addEventListener: (_, f) => { onClick = f; },
    body: { hasAttribute: (n) => ig && n === "data-ig-landing", getAttribute: () => null } };
  vm.runInNewContext(SRC, { window, document, location: u, URL, URLSearchParams,
    sessionStorage: { getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, v) } });
  const click = (href, key) => {
    const keyed = key ? { getAttribute: () => key } : null;
    onClick({ target: { closest: () => ({ href, getAttribute: () => null, hasAttribute: () => false,
      closest: (s) => (s === "[data-key]" ? keyed : null) }) } });
    return dataLayer.filter((x) => x.event === "gs_affiliate_click");
  };
  return { click, store, events: () => dataLayer };
}
const SITE = "https://goingsocial-deals.netlify.app";
const AMZ = "https://www.amazon.in/dp/B084FFQK38?tag=goingsocialig-21";

test("bio link: product, page, channel and campaign are on the click", () => {
  const e = visit({ url: SITE + "/ig.html?utm_source=instagram&utm_medium=bio&utm_campaign=bio_dec", ig: true }).click(AMZ);
  assert.equal(e.length, 1);
  const { item_id, page, channel, source, utm_medium, utm_campaign } = e[0];
  assert.deepEqual([item_id, page, channel, source, utm_medium, utm_campaign],
    ["B084FFQK38", "/ig.html", "instagram", "instagram", "bio", "bio_dec"]);
});

test("the campaign survives to the next page and a new campaign replaces it", () => {
  const { store } = visit({ url: SITE + "/ig.html?utm_source=instagram&utm_medium=bio&utm_campaign=c1", ig: true });
  let e = visit({ url: SITE + "/car.html", store, referrer: SITE + "/ig.html" }).click(AMZ)[0];
  assert.deepEqual([e.channel, e.source, e.utm_medium, e.utm_campaign], ["web", "instagram", "bio", "c1"]);
  e = visit({ url: SITE + "/car.html?utm_source=push", store }).click(AMZ)[0];
  assert.deepEqual([e.source, e.utm_medium, e.utm_campaign], ["push", undefined, undefined]);
});

test("a Wishlink click names the product it sits on", () => {
  const e = visit({ url: SITE + "/devotional.html" }).click("https://www.wishlink.com/share/6er8xa", "B0GGRWS65G")[0];
  assert.equal(e.item_id, "B0GGRWS65G");
  assert.equal(e.affiliate_network, "wishlink");
});

test("our own pages are never the traffic source, addresses are dropped, no consent means no event", () => {
  const store = new Map();
  visit({ url: SITE + "/", store, referrer: "https://www.google.com/" });
  assert.equal(visit({ url: SITE + "/car.html", store, referrer: SITE + "/" }).click(AMZ)[0].source, "www.google.com");
  assert.equal(visit({ url: SITE + "/?utm_source=x&utm_campaign=me@mail.com" }).click(AMZ)[0].utm_campaign, undefined);
  assert.equal(visit({ url: SITE + "/", consent: "denied" }).click(AMZ).length, 0);
});

test("an app click is its own event, never a shop click", () => {
  const v = visit({ url: SITE + "/ig.html", ig: true });
  assert.equal(v.click("https://play.google.com/store/apps/details?id=com.goingsocial.shivoham&referrer=utm_source%3Dinstagram").length, 0);
  const e = v.events().filter((x) => x.event === "gs_app_play_click");
  assert.equal(e.length, 1);
  assert.deepEqual([e[0].app, e[0].channel], ["com.goingsocial.shivoham", "instagram"]);
});
