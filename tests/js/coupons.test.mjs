// Unit tests for the pure helpers in deals-site/assets/coupons.js (dedupe, search, UTM). Run: node --test tests/js/
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const GSC = require("../../deals-site/assets/coupons.js");

test("deduper fires once per coupon per event type", () => {
  const once = GSC.makeDeduper();
  assert.equal(once("coupon_view", "plum-15"), true);
  assert.equal(once("coupon_view", "plum-15"), false);
  assert.equal(once("coupon_view", "mamaearth-10"), true);
  assert.equal(once("coupon_reveal", "plum-15"), true);
});

test("search requires every word, ignores case and punctuation", () => {
  assert.equal(GSC.matches("Plum 15% off sitewide beauty-grooming", "plum OFF"), true);
  assert.equal(GSC.matches("Plum 15% off sitewide", "plum kitchen"), false);
  assert.equal(GSC.matches("Mamaearth Onion Shampoo", ""), true);
});

test("utm picks only utm_source/medium/campaign", () => {
  assert.deepEqual(GSC.utm("?utm_source=telegram&utm_medium=channel&x=1&utm_campaign=dec%20sale"),
    { utm_source: "telegram", utm_medium: "channel", utm_campaign: "dec sale" });
  assert.deepEqual(GSC.utm(""), {});
});
