// Unit tests for the pure logic in deals-site/assets/site.js (search, filters, sort, URL state, lists, theme).
// Run: node --test tests/js/   (tests/test_site_upgrade.py runs this too when node is installed)
import { test } from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const GS = require("../../deals-site/assets/site.js");

const items = [
  { key: "K1", title: "Pigeon Amaze Plus Electric Kettle 1.5 L", brand: "Pigeon", category: "Home & Kitchen", type: "Electric kettle", blurb: "Stainless steel kettle", store: "Amazon", rank: 3, added: "2026-11-29", price: null },
  { key: "K2", title: "Pigeon Tesla Electric Kettle 1.5 L", brand: "Pigeon", category: "Home & Kitchen", type: "Electric kettle", blurb: "Matt blue kettle", store: "Amazon", rank: 1, added: "2026-11-30", price: 799 },
  { key: "P1", title: "Ambrane 10000mAh Power Bank", brand: "Ambrane", category: "Electronics", type: "Power bank", blurb: "Fast charging", store: "Amazon", rank: 2, added: "2026-11-28", price: 999 },
  { key: "S1", title: "SAF Wooden Framed Lord Shiva Canvas", brand: "SAF", category: "Shiva Paintings", type: "Shiva painting", blurb: "24x24 inches", store: "Flipkart", rank: 4, added: "", price: 450 },
];

test("search matches title, brand, type and category; all words must match", () => {
  assert.deepEqual(GS.search(items, "kettle").map((i) => i.key), ["K2", "K1"]);      // equal score -> rank order
  assert.deepEqual(GS.search(items, "pigeon tesla").map((i) => i.key), ["K2"]);
  assert.deepEqual(GS.search(items, "shiva painting").map((i) => i.key), ["S1"]);
  assert.deepEqual(GS.search(items, "electronics").map((i) => i.key), ["P1"]);
  assert.deepEqual(GS.search(items, "kettle shiva"), []);                          // AND across words
  assert.deepEqual(GS.search(items, "powerbank").map((i) => i.key), ["P1"]);       // joined words
  assert.deepEqual(GS.search(items, "  "), []);
  assert.equal(GS.search(items, "kettle", 1).length, 1);                           // suggestion limit
});

test("search is case/accent/punctuation insensitive and supports prefixes", () => {
  assert.deepEqual(GS.search(items, "KETT").map((i) => i.key), ["K2", "K1"]);
  assert.deepEqual(GS.search(items, "Amb-rane".replace("-", "")).map((i) => i.key), ["P1"]);
  assert.deepEqual(GS.search(items, "home & kitchen").map((i) => i.key).sort(), ["K1", "K2"]);
});

test("highlight escapes HTML and marks word starts only", () => {
  assert.equal(GS.highlight("Kettle <b>", "kett"), "<mark>Kett</mark>le &lt;b&gt;");
  assert.equal(GS.highlight("Tom & Jerry", "amp"), "Tom &amp; Jerry");             // never inside entities
  assert.equal(GS.highlight("Pigeon kettle", ""), "Pigeon kettle");
});

test("URL state round-trips and ignores defaults", () => {
  const st = GS.parseState("?q=kettle&brand=Pigeon,Ambrane&type=Electric%20kettle&sort=name&min=100");
  assert.equal(st.q, "kettle");
  assert.deepEqual(st.f.brand, ["Pigeon", "Ambrane"]);
  assert.deepEqual(st.f.type, ["Electric kettle"]);
  assert.equal(st.min, 100);
  assert.equal(st.max, null);
  const qs = GS.toQuery(st);
  assert.deepEqual(GS.parseState(qs), st);
  assert.equal(GS.toQuery(GS.parseState("")), "");
  assert.equal(GS.toQuery(GS.parseState("?sort=rec")), "");
  assert.equal(GS.parseState("?min=abc").min, null);
});

test("filters: OR within a group, AND across groups, price needs a verified price", () => {
  const st = GS.parseState("?brand=Pigeon,Ambrane");
  assert.deepEqual(GS.filterItems(items, st).map((i) => i.key).sort(), ["K1", "K2", "P1"]);
  const both = GS.parseState("?brand=Pigeon,Ambrane&category=Electronics");
  assert.deepEqual(GS.filterItems(items, both).map((i) => i.key), ["P1"]);
  const price = GS.parseState("?min=500&max=900");
  assert.deepEqual(GS.filterItems(items, price).map((i) => i.key), ["K2"]);          // K1 has no price -> excluded
  const withQ = GS.parseState("?q=kettle&brand=Pigeon");
  assert.deepEqual(GS.filterItems(items, withQ).map((i) => i.key).sort(), ["K1", "K2"]);
  assert.deepEqual(GS.filterItems(items, GS.parseState("?store=Flipkart")).map((i) => i.key), ["S1"]);
});

test("facet counts ignore the group's own selection", () => {
  const st = GS.parseState("?brand=Pigeon&category=Home%20%26%20Kitchen");
  assert.deepEqual(GS.facetCounts(items, st, "brand"), { Pigeon: 2 });
  assert.deepEqual(GS.facetCounts(items, GS.parseState("?brand=Pigeon"), "brand"), { Pigeon: 2, Ambrane: 1, SAF: 1 });
});

test("sorting: recommended, name, newest, price (unknown prices last)", () => {
  assert.deepEqual(GS.sortItems(items, "rec").map((i) => i.key), ["K2", "P1", "K1", "S1"]);
  assert.deepEqual(GS.sortItems(items, "name").map((i) => i.key), ["P1", "K1", "K2", "S1"]);
  assert.deepEqual(GS.sortItems(items, "new").map((i) => i.key), ["K2", "K1", "P1", "S1"]);
  assert.deepEqual(GS.sortItems(items, "price-asc").map((i) => i.key), ["S1", "K2", "P1", "K1"]);
  assert.deepEqual(GS.sortItems(items, "price-desc").map((i) => i.key), ["P1", "K2", "S1", "K1"]);
  assert.deepEqual(GS.sortItems(items, "rec", "tesla").map((i) => i.key)[0], "K2");
});

test("saved / recently viewed lists and theme toggle", () => {
  assert.deepEqual(GS.listAdd(["a", "b", "c"], "b", 3), ["b", "a", "c"]);
  assert.deepEqual(GS.listAdd(["a", "b", "c"], "d", 3), ["d", "a", "b"]);
  let [list, added] = GS.listToggle([], "K1");
  assert.deepEqual([list, added], [["K1"], true]);
  [list, added] = GS.listToggle(list, "K1");
  assert.deepEqual([list, added], [[], false]);
  assert.equal(GS.nextTheme(undefined, false), "dark");
  assert.equal(GS.nextTheme(undefined, true), "light");
  assert.equal(GS.nextTheme("dark", false), "light");
  assert.equal(GS.nextTheme("light", true), "dark");
});
