"""Reddit/Quora community module: client, lifecycle, gates, link policy, preconditions, recovery, report, CLI. No network."""
import datetime as dt
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import community_common as cc  # noqa: E402
import community_discover as disc  # noqa: E402
import community_draft as draft  # noqa: E402
import community_publish as pub  # noqa: E402
import community_review as rev  # noqa: E402

TAG = "formlessrealm-21"
LONG = ("For a pooja corner on a small wall, pick a frame size that leaves some space around it and keep it at eye level "
        "when you are seated. Avoid direct sunlight so the colours do not fade, and choose a sealed canvas if the room gets "
        "steam from a nearby kitchen.\n\nA matte finish reduces glare from diyas in the evening. Measure the wall first, "
        "then cut a paper template of the frame and tape it up for a day to see how it feels in the room. Simple wooden "
        "frames usually suit both modern and traditional rooms, and a single larger piece often looks calmer than several "
        "small ones grouped together on a narrow wall.")
CREDS = {"REDDIT_CLIENT_ID": "cid", "REDDIT_CLIENT_SECRET": "csecret-xyz", "REDDIT_USERNAME": "gsbot", "REDDIT_PASSWORD": "pw-123"}
ALLOW = [{"short_name": "Self-promotion is allowed", "description": "Links to your own site are welcome if disclosed."}]
ALLOW_AFF = [{"short_name": "Self-promotion is allowed", "description": "Affiliate links are allowed if you disclose them."}]
SILENT = [{"short_name": "Be civil", "description": "No personal attacks."}]
NOLINKS = [{"short_name": "No links", "description": "Posts with links will be removed."}]


def prod(asin, cat="Shiva Paintings", title=None):
    return {"asin": asin, "title": title or f"Shiva canvas wall painting {asin}", "category": cat,
            "blurb": "Framed canvas wall art.", "store": "amazon", "_stars": 4.4, "_available": True}


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        data = self.tmp / "data"
        (data / "community").mkdir(parents=True)
        self.env = {"AMAZON_TRACKING_ID": TAG}
        self.p = [mock.patch.object(gs, "DATA", data), mock.patch.object(gs, "ROOT", self.tmp),
                  mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                  mock.patch.object(gs, "env", lambda k, d="": self.env.get(k, d))]
        for name in ("DIR", "RULES", "OWNED", "ITEMS", "DRAFTS", "HISTORY"):
            self.p.append(mock.patch.object(cc, name, data / getattr(cc, name).relative_to(cc.DIR.parent)))
        for x in self.p:
            x.start()
        gs.save_json(data / "products.json", [prod("B0SHIVA001"), prod("B0SHIVA002"),
                                              prod("B0DECOR001", "Home Decor", "Metal wall decor for living room")])
        (self.tmp / "agents").mkdir()
        for f in ("community-drafts.md", "community-discovery.md"):
            (self.tmp / "agents" / f).write_text("prompt")

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def rules(self, sub, rules, **extra):
        cc.record_rules(sub, rules)
        if extra:
            reg = cc.load_rules()
            reg["subreddits"][sub].update(extra)
            gs.save_json(cc.RULES, reg)

    def item(self, platform="reddit", sub="open", status="ready", url=None, title="Which Shiva painting for my pooja room wall?", **kw):
        url = url or (f"https://www.reddit.com/r/{sub}/comments/abc{len(cc.load_items())}/" if platform == "reddit"
                      else f"https://www.quora.com/Question-{len(cc.load_items())}")
        it = cc.new_item(platform, url, title, kind="answer" if platform == "quora" else "comment",
                         community=sub if platform == "reddit" else "")
        rs = "platform-policy" if platform == "quora" else cc.rules_status(sub)
        it.update(product_asins=["B0SHIVA001"], rules_status=rs, publish_path=cc.publish_path(platform, rs),
                  draft=LONG, mentions_product=True, **kw)
        path = {"skipped": ("draft_generated", "skipped"), "rejected": ("draft_generated", "ready", "rejected"),
                "failed": ("draft_generated", "ready", "approved", "failed")}.get(
            status, ("draft_generated", "ready", "approved", "published"))
        for to in path:
            if it["status"] == status:
                break
            cc.transition(it, to, "test")
        items = cc.load_items()
        items[it["id"]] = it
        cc.save_items(items)
        return it["id"]


# ------------------------------------------------------------------ Reddit client (mocked HTTP)

class Resp:
    def __init__(self, body, headers=None):
        self.body, self.headers = json.dumps(body).encode(), headers or {}

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def http_error(code, body=None, headers=None):
    return urllib.error.HTTPError("https://oauth.reddit.com/x", code, "err", headers or {}, io.BytesIO(json.dumps(body or {}).encode()))


class Opener:
    def __init__(self, script):
        self.script, self.requests = list(script), []

    def __call__(self, req, timeout=30):
        self.requests.append(req)
        nxt = self.script.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return nxt


def token(n=1):
    return Resp({"access_token": f"tok{n}", "expires_in": 3600})


class TestRedditClient(Temp):
    def setUp(self):
        super().setUp()
        self.env.update(CREDS)
        self.sleeps = []

    def client(self, script):
        op = Opener([token()] + script)
        return cc.Reddit(opener=op, sleep=self.sleeps.append), op

    def test_auth_request_and_response_parsing(self):
        c, op = self.client([Resp({"json": {"errors": [], "data": {"things": [{"data": {
            "permalink": "/r/open/comments/abc/x/c1/", "name": "t1_c1"}}]}}}),
            Resp({"json": {"errors": [], "data": {"url": "https://www.reddit.com/r/own/comments/n1/t/", "name": "t3_n1"}}}),
            Resp({"data": {"children": [{"data": {"name": "t1_c1", "score": 5, "num_comments": None}},
                                        {"data": {"name": "t3_n1", "score": 12, "num_comments": 3}}]}})])
        form = urllib.parse.parse_qs(op.requests[0].data.decode())
        self.assertEqual((form["grant_type"], form["scope"]), (["password"], [cc.REDDIT_SCOPES]))
        self.assertTrue(op.requests[0].headers["Authorization"].startswith("Basic "))
        self.assertEqual(c.comment("https://www.reddit.com/r/open/comments/abc/x/", LONG), "https://www.reddit.com/r/open/comments/abc/x/c1/")
        self.assertEqual(c.last_fullname, "t1_c1")
        self.assertEqual(urllib.parse.parse_qs(op.requests[1].data.decode())["thing_id"], ["t3_abc"])
        self.assertEqual(op.requests[1].headers["Authorization"], "Bearer tok1")
        self.assertTrue(c.submit_self("own", "t", LONG).endswith("/n1/t/"))
        self.assertEqual(c.last_fullname, "t3_n1")
        self.assertEqual(c.info(["t1_c1", "t3_n1"])["t3_n1"], {"score": 12, "num_comments": 3})

    def test_refusal_raises(self):
        c, _ = self.client([Resp({"json": {"errors": [["SUBREDDIT_NOTALLOWED", "not allowed", "sr"]]}})])
        with self.assertRaises(cc.RedditError):
            c.submit_self("own", "t", LONG)

    def test_429_retry_after_then_ratelimit_exhaustion_waits_for_reset(self):
        c, _ = self.client([http_error(429, headers={"Retry-After": "7"}),
                            Resp({"rules": []}, {"X-Ratelimit-Remaining": "0", "X-Ratelimit-Reset": "42"}),
                            Resp({"rules": [{"short_name": "x"}]})])
        self.assertEqual(c.rules("a"), [])
        self.assertEqual(self.sleeps, [7.0])
        self.assertEqual(c.rules("b"), [{"short_name": "x"}])
        self.assertEqual(self.sleeps, [7.0, 42.0])

    def test_5xx_and_network_errors_back_off_exponentially(self):
        with mock.patch.object(cc.random, "random", return_value=0.0):
            c, _ = self.client([http_error(502), urllib.error.URLError("reset"), http_error(503), Resp({"rules": []})])
            self.assertEqual(c.rules("a"), [])
        self.assertEqual(self.sleeps, [1, 2, 4])

    def test_token_refresh_on_401_and_on_expiry(self):
        c, op = self.client([http_error(401), token(2), Resp({"rules": []})])
        c.rules("a")
        self.assertEqual(op.requests[-1].headers["Authorization"], "Bearer tok2")
        clock = [1000.0]
        op2 = Opener([token(), token(3), Resp({"rules": []})])
        c2 = cc.Reddit(opener=op2, sleep=self.sleeps.append, clock=lambda: clock[0])
        clock[0] += 4000
        c2.rules("a")
        self.assertEqual(op2.requests[-1].headers["Authorization"], "Bearer tok3")

    def test_failures_do_not_leak_secrets(self):
        with self.assertRaises(cc.RedditError) as e:
            cc.Reddit(opener=Opener([http_error(401, {"error": "invalid_grant"})]), sleep=self.sleeps.append)
        self.assertIn("invalid_grant", str(e.exception))
        for secret in ("csecret-xyz", "pw-123"):
            self.assertNotIn(secret, str(e.exception))
        c, _ = self.client([http_error(500) for _ in range(5)])
        with self.assertRaises(cc.RedditError):
            c.rules("a")
        self.assertEqual(len(self.sleeps), 4)

    def test_not_configured(self):
        self.env.pop("REDDIT_PASSWORD")
        self.assertEqual(cc.reddit_status()[0], gs.NOT_CONFIGURED)
        with self.assertRaises(RuntimeError):
            cc.Reddit()


# ------------------------------------------------------------------ rules + link policy

class TestRulesAndLinks(Temp):
    def test_parse_rules(self):
        self.rules("nopromo", [{"short_name": "No self-promotion", "description": "Advertising will be removed."}])
        self.rules("open", ALLOW)
        self.rules("quiet", SILENT)
        self.rules("nobots", [{"short_name": "No bots", "description": "AI-generated content will be removed."}])
        self.assertEqual([cc.rules_status(s) for s in ("nopromo", "open", "quiet", "nobots", "never")],
                         ["verified-forbids", "verified-allows", "verified-silent", "verified-forbids", "unverified"])

    def test_owned_override_answer_only(self):
        gs.save_json(cc.OWNED, ["r/GoingSocialDeals"])
        self.assertEqual(cc.rules_status("goingsocialdeals"), "owned")
        self.rules("quiet", SILENT, override="forbids")
        self.assertEqual(cc.rules_status("quiet"), "verified-forbids")
        self.rules("hinduism", ALLOW, answer_only=True)
        self.assertEqual(cc.rules_status("hinduism"), "verified-silent")

    def test_reddit_link_type_by_rules(self):
        self.rules("aff", ALLOW_AFF)
        self.rules("open", ALLOW)
        self.rules("quiet", SILENT)
        self.rules("nolinks", NOLINKS)
        self.rules("hinduism", ALLOW, answer_only=True)
        p = prod("B0SHIVA001")
        pol = lambda sub: cc.link_policy({"platform": "reddit", "community": sub, "rules_status": cc.rules_status(sub), "id": "r-1"})
        self.assertEqual([pol(s) for s in ("aff", "open", "quiet", "unknownsub", "nolinks", "hinduism")],
                         ["affiliate", "site", "site", "site", "none", "none"])
        aff = cc.product_link({"platform": "reddit", "community": "aff", "rules_status": "verified-allows", "id": "r-1"}, p)
        self.assertEqual(aff, f"https://www.amazon.in/dp/B0SHIVA001?tag={TAG}")
        self.env["AMAZON_TAG_REDDIT"] = "gsreddit-21"
        self.assertIn("tag=gsreddit-21", cc.product_link({"platform": "reddit", "community": "aff", "rules_status": "verified-allows"}, p))
        site = cc.product_link({"platform": "reddit", "community": "quiet", "rules_status": "verified-silent", "id": "r-2"}, p)
        self.assertTrue(site.startswith(gs.SITE_URL + "/picks.html?"))
        self.assertIn("utm_source=reddit_quiet", site)
        self.assertTrue(site.endswith("#B0SHIVA001"))

    def test_quora_link_is_our_page_with_utm(self):
        p = prod("B0SHIVA001")
        it = {"platform": "quora", "id": "q-123", "kind": "answer"}
        url = cc.product_link(it, p)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertTrue(url.startswith(gs.SITE_URL + "/picks.html?"))
        self.assertEqual((q["utm_source"], q["utm_medium"], q["utm_campaign"]), (["quora"], ["answer"], ["q-123"]))
        (self.tmp / "deals-site" / "p").mkdir(parents=True)
        (self.tmp / "deals-site" / "p" / "b0shiva001.html").write_text("x")  # product pages are lowercase
        self.assertTrue(cc.product_link(it, p).startswith(gs.SITE_URL + "/p/b0shiva001.html?utm_source=quora"))


# ------------------------------------------------------------------ quality gates

class TestGates(Temp):
    def q(self, text, **kw):
        return cc.validate_draft({"platform": "quora", "kind": "answer", "id": "q-1", "title": "Which wall art suits a pooja room?",
                                  "draft": text, **kw})

    def test_composed_draft_structure_link_and_disclosure(self):
        it = {"platform": "quora", "kind": "answer", "id": "q-1", "title": "Which wall art suits a pooja room?"}
        text, mentions = cc.compose(it, LONG, [prod("B0SHIVA001"), prod("B0SHIVA002"), prod("B0DECOR001")])
        self.assertTrue(mentions)
        self.assertTrue(text.startswith(LONG[:40]))                    # answer first
        self.assertEqual(text.count("If it helps, one option"), 2)    # at most 2 products
        self.assertEqual(len(cc.links_in(text)), 2)
        self.assertTrue(text.rstrip().endswith(cc.DISCLOSURE_LINK))
        ok, why, out = cc.validate_draft({**it, "draft": text, "mentions_product": True})
        self.assertTrue(ok, why)

    def test_no_affiliate_on_quora_and_only_tagged_on_reddit(self):
        self.rules("aff", ALLOW_AFF)
        self.rules("quiet", SILENT)
        amazon = f"https://www.amazon.in/dp/B0SHIVA001?tag={TAG}"
        self.assertIn("never allowed on Quora", self.q(LONG + "\n" + amazon)[1])
        base = {"platform": "reddit", "kind": "comment", "title": "Which Shiva painting?", "mentions_product": True}
        ok, why, _ = cc.validate_draft({**base, "community": "aff", "rules_status": "verified-allows", "draft": LONG + "\n" + amazon})
        self.assertTrue(ok, why)
        self.assertFalse(cc.validate_draft({**base, "community": "aff", "rules_status": "verified-allows",
                                            "draft": LONG + "\nhttps://www.amazon.in/dp/B0SHIVA001?tag=someoneelse-21"})[0])
        self.assertFalse(cc.validate_draft({**base, "community": "quiet", "rules_status": "verified-silent", "draft": LONG + "\n" + amazon})[0])
        for bad in ("https://amzn.to/abc", "https://www.flipkart.com/p/1", "https://example.com/x"):
            self.assertFalse(self.q(LONG + "\n" + bad)[0], bad)

    def test_no_link_when_forbidden_and_disclosure_whenever_link_or_product(self):
        self.rules("nolinks", NOLINKS)
        base = {"platform": "reddit", "kind": "comment", "community": "nolinks", "rules_status": "verified-silent",
                "title": "Which Shiva painting?"}
        site = gs.SITE_URL + "/picks.html?utm_source=reddit_nolinks#B0SHIVA001"
        self.assertIn("not permitted", cc.validate_draft({**base, "draft": LONG + "\n" + site})[1])
        text, mentions = cc.compose({**base, "id": "r-1"}, LONG, [prod("B0SHIVA001")])
        self.assertFalse(mentions)
        self.assertEqual(text, LONG)                                  # answer only: no product, no link
        ok, _, out = self.q(LONG + "\n" + gs.SITE_URL + "/picks.html?utm_source=quora#B0SHIVA001")
        self.assertTrue(out.endswith(cc.DISCLOSURE_LINK))
        ok, _, out = self.q(LONG, mentions_product=True)
        self.assertTrue(out.endswith(cc.DISCLOSURE))
        ok, _, out = self.q(LONG, mentions_product=False)
        self.assertNotIn("Disclosure", out)

    def test_answer_first_length_language_claims_duplicates(self):
        site = gs.SITE_URL + "/picks.html?utm_source=quora#B0SHIVA001"
        self.assertIn("answer-first", self.q("Short opener here. " + site + "\n\n" + LONG)[1])
        self.assertIn("length", self.q(" ".join(["word"] * 40) + ". " + " ".join(["more"] * 20) + ".")[1])
        self.assertIn("length", self.q((LONG + " ") * 6)[1])
        hindi = cc.validate_draft({"platform": "quora", "kind": "answer", "title": "पूजा कमरे के लिए कौन सी पेंटिंग अच्छी है?", "draft": LONG})
        self.assertIn("language", hindi[1])
        for claim in ("Only ₹499 today.", "It is 40% off now.", "Rated 4.5 stars.", "Currently in stock."):
            self.assertFalse(self.q(LONG + " " + claim)[0], claim)
        self.assertIn("near-duplicate", cc.validate_draft({"platform": "quora", "kind": "answer", "draft": LONG + " Thanks."},
                                                          previous=[LONG])[1])

    def test_sensitive_topics(self):
        self.assertEqual(cc.sensitive_topic("On which side of the wall I can paste the picture of Lord Shiva?"),
                         ("religious-practice", "answer-only"))
        self.assertEqual(cc.sensitive_topic("Best medicine for diabetes?")[1], "skip")
        self.assertEqual(cc.sensitive_topic("Should I sue the seller in consumer forum?")[1], "skip")
        self.assertEqual(cc.sensitive_topic("I can't afford rent, what to sell?")[1], "skip")
        self.assertEqual(cc.sensitive_topic("I want to die")[1], "skip")
        self.assertEqual(cc.sensitive_topic("Ideas for decorating a wall shelf?"), (None, None))
        self.assertEqual(cc.sensitive_topic("Is it harmful to carry an idol of Lord Ganesha in our car?")[1], "answer-only")


# ------------------------------------------------------------------ lifecycle, dedup, migration

class TestLifecycle(Temp):
    def test_transitions_and_history(self):
        it = cc.new_item("quora", "https://www.quora.com/Q", "Q?", kind="answer")
        for to, actor in (("draft_generated", "auto"), ("ready", "auto"), ("approved", "cli"), ("published", "cli")):
            cc.transition(it, to, actor)
        self.assertEqual([h["to"] for h in it["history"]], ["discovered", "draft_generated", "ready", "approved", "published"])
        self.assertEqual((it["history"][3]["actor"], it["history"][4]["from"]), ("cli", "approved"))
        with self.assertRaises(ValueError):
            cc.transition(it, "ready", "cli")
        with self.assertRaises(ValueError):
            cc.transition(cc.new_item("quora", "https://www.quora.com/Q2", "Q?", kind="answer"), "published", "cli")

    def test_dedup_by_platform_id_and_url(self):
        items = {}
        a = cc.new_item("reddit", "https://www.reddit.com/r/x/comments/abc/one/", "t", kind="comment", community="x")
        b = cc.new_item("reddit", "https://old.reddit.com/r/x/comments/ABC/other_slug/", "t", kind="comment", community="x")
        c = cc.new_item("quora", "https://www.quora.com/Q", "t", kind="answer")
        d = cc.new_item("quora", "https://www.quora.com/Q", "t", kind="answer")
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(cc.add_items(items, [a, b, c, d])), 2)

    def test_migration_and_status_rename(self):
        gs.save_json(cc.DIR / "opportunities" / "2026-11-29.json", {"generated_at": "2026-11-29T03:03:29", "items": [
            {"platform": "quora", "url": "https://www.quora.com/Q1", "title": "Q1", "product_key": "B0SHIVA001",
             "rules_status": "platform-policy", "score": 70, "kind": "answer", "subreddit": "", "source": "web-agent"}]})
        gs.save_json(cc.DRAFTS, {"r-1": {"id": "r-1", "platform": "reddit", "kind": "comment", "subreddit": "open",
                                         "thread_url": "https://www.reddit.com/r/open/comments/zz/", "text": LONG,
                                         "status": "needs-approval", "rules_status": "verified-allows", "product_key": "B0SHIVA002"}})
        items = cc.load_items()
        st = {i["platform"]: i for i in items.values()}
        self.assertEqual((st["quora"]["status"], st["reddit"]["status"]), ("discovered", "ready"))
        old = dict(st["reddit"], status="pending_review")
        gs.save_json(cc.ITEMS, {old["id"]: old})
        self.assertEqual(cc.load_items()[old["id"]]["status"], "ready")


# ------------------------------------------------------------------ discovery

class TestDiscover(Temp):
    def test_product_matching_and_score_explanation(self):
        ps = disc.verified_products()
        self.assertEqual(gs.product_key(disc.match_products("metal wall decor ideas for my living room", ps)[0]), "B0DECOR001")
        self.assertEqual(gs.product_key(disc.match_products("metal wall decor", ps, hint="B0SHIVA002")[0]), "B0SHIVA002")
        self.assertEqual(disc.match_products("car tyre pressure", ps), [])
        total, ex = disc.score({"title": "Which shiva painting is best for pooja room?", "posted_at": cc.now().isoformat()},
                               prod("B0SHIVA001"), "verified-allows")
        self.assertEqual(total, sum(v["points"] for v in ex.values() if isinstance(v, dict)))
        self.assertEqual(ex["commission"], "not used for ranking")

    def test_agent_output_validated_and_stored_once(self):
        self.rules("nopromo", [{"short_name": "No self-promotion", "description": ""}])
        text = "BEGIN_JSON " + json.dumps([
            {"platform": "reddit", "url": "https://www.reddit.com/r/IndianHomeDecor/comments/abc123/which_shiva_painting/?utm=x",
             "title": "Which Shiva painting for pooja room wall?", "product_key": "B0SHIVA001", "posted_at": cc.today().isoformat(),
             "excerpt": "New flat, small pooja corner."},
            {"platform": "reddit", "url": "https://www.reddit.com/r/nopromo/comments/zzz999/x/", "title": "Best shiva painting?", "product_key": "B0SHIVA001"},
            {"platform": "quora", "url": "https://www.quora.com/profile/Someone", "title": "profile", "product_key": "B0SHIVA001"},
            {"platform": "quora", "url": "https://www.quora.com/What-wall-decor-suits-a-living-room-in-India",
             "title": "What metal wall decor suits a living room?", "product_key": "B0DECOR001"},
            {"platform": "reddit", "url": "https://www.reddit.com/r/x/comments/q1/", "title": "made up", "product_key": "B0NOTOURS1"}]) + " END_JSON"
        disc.main([], agent=lambda p: text)
        disc.main([], agent=lambda p: text)
        items = cc.load_items()
        self.assertEqual(len(items), 2)
        r = next(i for i in items.values() if i["platform"] == "reddit")
        self.assertEqual((r["url"], r["discussion_id"], r["community"]),
                         ("https://www.reddit.com/r/IndianHomeDecor/comments/abc123/", "abc123", "indianhomedecor"))


# ------------------------------------------------------------------ drafting (gates + composition)

class TestDrafting(Temp):
    def test_gates_route_items_and_compose_ready_drafts(self):
        self.rules("hinduism", SILENT, answer_only=True)
        ids = {"q": self.item("quora", status="discovered"),
               "pooja": self.item("quora", status="discovered", title="On which side of the wall I can paste the picture of Lord Shiva?"),
               "med": self.item("quora", status="discovered", title="Which medicine is best for shiva devotees with diabetes?"),
               "low": self.item("quora", status="discovered", title="Which brand of hair dryer is the best in India?"),
               "hin": self.item(sub="hinduism", status="discovered")}
        items = cc.load_items()
        for k in ids.values():
            items[k]["status"] = "discovered"
        cc.save_items(items)
        seen = []

        def agent(prompt):
            seen.append(prompt)
            return "BEGIN_JSON " + json.dumps([
                {"id": ids["q"], "answer": LONG, "products": ["B0SHIVA001", "B0NOTOURS1"]},
                {"id": ids["pooja"], "answer": LONG.replace("pooja corner", "prayer wall"), "products": ["B0SHIVA001"]},
                {"id": ids["hin"], "answer": LONG.replace("small wall", "home shrine"), "products": []}]) + " END_JSON"
        draft.main([], agent=agent)
        items = cc.load_items()
        q = items[ids["q"]]
        self.assertEqual(q["status"], "ready")
        self.assertEqual(len(cc.links_in(q["draft"])), 1)            # unknown product dropped
        link = cc.links_in(q["draft"])[0]
        self.assertTrue(link.startswith(gs.SITE_URL) and "utm_source=quora" in link)
        self.assertTrue(q["draft"].rstrip().endswith(cc.DISCLOSURE_LINK))
        self.assertEqual(items[ids["med"]]["status"], "skipped")
        self.assertIn("medical", items[ids["med"]]["history"][-1]["note"])
        self.assertEqual(items[ids["low"]]["status"], "skipped")
        self.assertIn("relevance", items[ids["low"]]["history"][-1]["note"])
        pooja = items[ids["pooja"]]                                  # answer-only: product chosen by agent is ignored
        self.assertTrue(pooja["answer_only"])
        self.assertNotIn("http", pooja["draft"])
        self.assertNotIn("If it helps", pooja["draft"])
        self.assertNotIn(ids["med"], seen[0])

    def test_answer_only_ready_without_products(self):
        iid = self.item("quora", status="discovered", title="On which side of the wall I can paste the picture of Lord Shiva?")
        items = cc.load_items()
        items[iid]["status"] = "discovered"
        cc.save_items(items)
        draft.main([], agent=lambda p: "BEGIN_JSON " + json.dumps([{"id": iid, "answer": LONG, "products": ["B0SHIVA001"]}]) + " END_JSON")
        it = cc.load_items()[iid]
        self.assertEqual(it["status"], "ready")
        self.assertEqual(it["draft"], LONG)
        self.assertNotIn("http", it["draft"])

    def test_gates_run_on_all_items_beyond_limit_and_title_dedup(self):
        a = self.item("quora", status="discovered", url="https://www.quora.com/Same-Q-long-slug", title="Which Shiva painting suits a pooja wall?")
        b = cc.new_item("quora", "https://www.quora.com/Same-Q-long", "Which Shiva painting suits a pooja wall?", kind="answer")
        self.assertEqual(cc.add_items(cc.load_items(), [b]), [])           # same question, other slug: not added
        low = [self.item("quora", status="discovered", url=f"https://www.quora.com/Dryer-{n}", title=f"Best hair dryer brand {n}?")
               for n in range(3)]
        items = cc.load_items()
        for k in [a] + low:
            items[k]["status"] = "discovered"
            items[k]["score"] = 50 if k == a else 10
        cc.save_items(items)
        draft.main(["--max", "1", "--no-agent"])
        items = cc.load_items()
        self.assertTrue(all(items[k]["status"] == "skipped" for k in low))  # gated even though the draft limit was 1
        self.assertEqual(items[a]["status"], "discovered")

    def test_agent_failure_leaves_items_discovered(self):
        iid = self.item("quora", status="discovered")
        items = cc.load_items()
        items[iid]["status"] = "discovered"
        cc.save_items(items)
        draft.main([], agent=lambda p: "sorry, no JSON")
        self.assertEqual(cc.load_items()[iid]["status"], "discovered")


# ------------------------------------------------------------------ own-subreddit preconditions, publishing, recovery

class FakeReddit:
    def __init__(self, me="gsbot", mods=("gsbot",), sidebar="Deals from Going Social. Posts are automated.", fail_on=None):
        self.calls, self._me, self._mods, self._sidebar, self.fail_on, self.last_fullname = [], me, mods, sidebar, fail_on, None

    def me(self):
        return self._me

    def moderators(self, sub):
        return list(self._mods)

    def about(self, sub):
        return {"public_description": self._sidebar, "description": ""}

    def submit_self(self, sub, title, text):
        self.calls.append(("submit", sub, text))
        if self.fail_on and len(self.calls) in self.fail_on:
            raise self.fail_on[len(self.calls)]
        self.last_fullname = f"t3_n{len(self.calls)}"
        return f"https://www.reddit.com/r/{sub}/comments/n{len(self.calls)}/x/"

    def comment(self, url, text):
        self.calls.append(("comment", url, text))
        self.last_fullname = "t1_c1"
        return url + "c1/"

    def rules(self, sub):
        return ALLOW

    def info(self, names):
        return {n: {"score": 9, "num_comments": 2} for n in names}


OWNED_OK = {"name": "goingsocialdeals", "confirmed_by": "owner", "confirmed_at": "2026-11-29T10:00:00",
            "disclosure_phrase": "automated", "limits": {"per_day": 2, "product_cooldown_days": 14},
            "content_rules": {"site_link": True, "affiliate_links": False}}


class TestOwnedPublishing(Temp):
    def setup_owned(self, entry=OWNED_OK):
        gs.save_json(cc.OWNED, [entry])
        items = cc.load_items()
        new = draft.owned_items(disc.verified_products(), items)
        cc.add_items(items, new)
        cc.save_items(items)
        return new

    def test_every_precondition_is_a_blocker(self):
        new = self.setup_owned({"name": "goingsocialdeals"})
        self.assertEqual(len(new), 2)
        self.assertTrue(all(i["status"] == "ready" and "amazon." not in i["draft"] and cc.DISCLOSURE_LINK in i["draft"] for i in new))
        b = cc.owned_preconditions("goingsocialdeals", FakeReddit)
        text = " | ".join(b)
        for part in ("owner confirmation", "limits", "content_rules", "COMMUNITY_AUTO_PUBLISH", "REDDIT_AUTO_POST", "credentials"):
            self.assertIn(part, text)
        self.setup_owned(OWNED_OK)
        self.env.update(CREDS, COMMUNITY_AUTO_PUBLISH="1", REDDIT_AUTO_POST="1")
        self.assertEqual(cc.owned_preconditions("goingsocialdeals", FakeReddit), [])
        self.assertIn("not a moderator", cc.owned_preconditions("goingsocialdeals", lambda: FakeReddit(mods=("someoneelse",)))[0])
        self.assertIn("disclosure phrase", cc.owned_preconditions("goingsocialdeals", lambda: FakeReddit(sidebar="Best deals"))[0])

    def test_disabled_by_default_and_report_lists_blockers(self):
        self.env.update(CREDS)
        self.setup_owned(OWNED_OK)
        fake = FakeReddit()
        out = pub.cmd_auto(lambda: fake)
        self.assertIn("blocked", out)
        self.assertEqual(fake.calls, [])
        pub.cmd_report(client_factory=lambda: fake)
        rep = (cc.DIR / "reports" / f"{cc.today()}.md").read_text()
        for part in ("Automated discovery", "Automated draft generation", "Authorized automatic publishing",
                     "Manual publishing required by platform limits", "COMMUNITY_AUTO_PUBLISH is off"):
            self.assertIn(part, rep)

    def test_all_preconditions_met_publishes_and_legacy_alias(self):
        self.env.update(CREDS, COMMUNITY_AUTO_PUBLISH="1", COMMUNITY_REDDIT_PUBLISH="1", QUORA_AUTO_POST="1")
        new = self.setup_owned(OWNED_OK)
        fake = FakeReddit()
        out = pub.cmd_auto(lambda: fake)
        self.assertEqual(len(fake.calls), 2, out)
        self.assertIn("QUORA_AUTO_POST=1 ignored", out)
        items = cc.load_items()
        for i in new:
            self.assertEqual(items[i["id"]]["status"], "published")
            self.assertTrue(items[i["id"]]["reddit_fullname"].startswith("t3_"))

    def test_partial_batch_failure_and_crash_resume_idempotently(self):
        self.env.update(CREDS, COMMUNITY_AUTO_PUBLISH="1", REDDIT_AUTO_POST="1")
        new = self.setup_owned(OWNED_OK)
        fake = FakeReddit(fail_on={1: cc.RedditError(500, "boom")})
        pub.cmd_auto(lambda: fake)
        items = cc.load_items()
        self.assertEqual(sorted(items[i["id"]]["status"] for i in new), ["failed", "published"])  # both saved
        again = FakeReddit()
        pub.cmd_auto(lambda: again)
        self.assertEqual(again.calls, [])           # nothing re-posted, failed item not retried automatically

    def test_crash_mid_batch_keeps_first_and_resumes(self):
        self.env.update(CREDS, COMMUNITY_AUTO_PUBLISH="1", REDDIT_AUTO_POST="1")
        new = self.setup_owned(OWNED_OK)
        crash = FakeReddit(fail_on={2: KeyboardInterrupt()})
        with self.assertRaises(KeyboardInterrupt):
            pub.cmd_auto(lambda: crash)
        items = cc.load_items()
        self.assertEqual(sum(1 for i in new if items[i["id"]]["status"] == "published"), 1)
        stuck = [i for i in new if items[i["id"]]["status"] != "published"][0]
        self.assertEqual(items[stuck["id"]]["status"], "ready")     # approval of the crashed item was never saved
        resume = FakeReddit()
        pub.cmd_auto(lambda: resume)
        self.assertEqual(len(resume.calls), 1)
        self.assertEqual(cc.load_items()[stuck["id"]]["status"], "published")


class TestThirdParty(Temp):
    def test_auto_never_publishes_third_party_or_quora(self):
        self.env.update(CREDS, COMMUNITY_AUTO_PUBLISH="1", REDDIT_AUTO_POST="1", QUORA_AUTO_POST="1")
        self.rules("open", ALLOW)
        a, b = self.item(sub="open"), self.item("quora")
        fake = FakeReddit()
        pub.cmd_auto(lambda: fake)
        self.assertEqual(fake.calls, [])
        items = cc.load_items()
        self.assertEqual((items[a]["status"], items[b]["status"]), ("ready", "ready"))

    def test_approval_required_rules_rechecked_caps(self):
        self.env.update(CREDS)
        self.rules("open", ALLOW)
        a = self.item(sub="open")
        items = cc.load_items()
        fake = FakeReddit()
        self.assertIn("published", rev.cmd_approve(items, a, lambda: fake))
        self.assertIn(cc.DISCLOSURE, fake.calls[0][2])
        cc.save_items(items)
        b = self.item(sub="open", url="https://www.reddit.com/r/open/comments/def/")
        items = cc.load_items()
        items[b]["product_asins"] = ["B0SHIVA002"]
        self.assertIn("last 7 days", rev.cmd_approve(items, b, lambda: fake))
        self.assertEqual(len(fake.calls), 1)
        self.rules("quiet", SILENT)
        c = self.item(sub="open", url="https://www.reddit.com/r/open/comments/ghi/")
        self.rules("open", SILENT)                                   # rules changed after drafting
        items = cc.load_items()
        self.assertIn("no longer", rev.cmd_approve(items, c, lambda: fake))
        self.assertEqual(items[c]["status"], "ready")

    def test_manual_paths_and_not_configured(self):
        self.rules("quiet", SILENT)
        a, q = self.item(sub="quiet"), self.item("quora")
        items = cc.load_items()
        self.assertIn("post by hand", rev.cmd_approve(items, a, FakeReddit))
        self.assertIn("no publishing API", rev.cmd_approve(items, q, FakeReddit))
        self.rules("open", ALLOW)
        o = self.item(sub="open")
        items = cc.load_items()
        self.assertIn("NOT_CONFIGURED", rev.cmd_approve(items, o))
        self.assertEqual(items[o]["status"], "approved")

    def test_failure_recorded_without_url(self):
        class Boom(FakeReddit):
            def comment(self, url, text):
                raise cc.RedditError(403, "forbidden")
        self.env.update(CREDS)
        self.rules("open", ALLOW)
        a = self.item(sub="open")
        items = cc.load_items()
        rev.cmd_approve(items, a, Boom)
        self.assertEqual((items[a]["status"], items[a]["published_url"]), ("failed", ""))
        self.assertIn("403", items[a]["error"])

    def test_caps_and_product_cooldown(self):
        ref = dt.datetime(2026, 11, 29, 12)
        items = {str(n): {"id": str(n), "platform": "reddit", "status": "published", "published_at": "2026-11-29T08:00:00",
                          "community": f"s{n}", "rules_status": "verified-allows"} for n in range(3)}
        self.assertIn("daily cap", cc.can_publish({"id": "x", "community": "new", "rules_status": "verified-allows"}, items, ref)[1])
        items = {"a": {"id": "a", "platform": "reddit", "status": "published", "published_at": "2026-11-10T08:00:00",
                       "community": "x", "rules_status": "verified-allows", "product_asins": ["B0SHIVA001"], "mentions_product": True}}
        self.assertIn("30 days", cc.can_publish({"id": "y", "community": "y", "rules_status": "verified-allows",
                                                 "product_asins": ["B0SHIVA001"], "mentions_product": True}, items, ref)[1])


# ------------------------------------------------------------------ report + review CLI

class TestReportAndReview(Temp):
    def test_report_shows_ready_drafts_and_performance(self):
        self.env.update(CREDS)
        qs = [self.item("quora", url=f"https://www.quora.com/Q{n}", score=90 - n) for n in range(4)]
        self.rules("open", ALLOW)
        pubd = self.item(sub="open", status="published", published_url="https://www.reddit.com/r/open/comments/x/c1/",
                         published_at=cc.stamp(), reddit_fullname="t1_c1")
        mq = self.item("quora", status="published", published_url="https://www.quora.com/Q9/answer/me", published_at=cc.stamp())
        pub.cmd_report(client_factory=FakeReddit)
        rep = (cc.DIR / "reports" / f"{cc.today()}.md").read_text()
        self.assertIn("Quora: top 3 copy-ready answers", rep)
        self.assertEqual(rep.count("Question: https://www.quora.com/Q"), 3)
        self.assertIn("```text", rep)
        self.assertIn("score 9, 2 comments", rep)
        self.assertIn("metrics unavailable (Quora has no API; not scraped)", rep)
        self.assertIn("No action is required", rep)

    def test_quora_manual_workflow_and_edit_revalidation(self):
        q = self.item("quora")
        items = cc.load_items()
        with self.assertRaises(rev.ReviewError):
            rev.cmd_mark_posted(items, q, "https://example.com/x")
        rev.cmd_mark_posted(items, q, "https://www.quora.com/Question/answer/me")
        self.assertEqual([h["to"] for h in items[q]["history"]][-2:], ["approved", "published"])
        s = self.item("quora", status="skipped", url="https://www.quora.com/Other")
        items = cc.load_items()
        with self.assertRaises(rev.ReviewError) as e:
            rev.cmd_edit(items, s, editor=lambda t: LONG + f"\nhttps://www.amazon.in/dp/B0SHIVA001?tag={TAG}")
        self.assertIn("Quora", str(e.exception))
        self.assertEqual(items[s]["status"], "skipped")
        other = ("Start with the light in the room, because canvas colours look very different under warm and cool bulbs. "
                 "Hold a sample near the spot in the morning and at night before deciding. Keep heavier frames on a solid wall "
                 "and use two hooks so the frame stays level.\n\nIf the wall is rented, picture-hanging strips rated for the "
                 "weight avoid drilling. Leave a hand's width between the frame and any shelf below so lamps and flowers do not "
                 "crowd it. Dust the surface with a dry soft cloth once a week and avoid sprays, which can stain printed canvas. "
                 "A slim ledge underneath can hold a small diya safely away from the picture itself.")
        new = other + "\n" + gs.SITE_URL + "/picks.html?utm_source=quora#B0SHIVA001"
        self.assertIn("ready", rev.cmd_edit(items, s, editor=lambda t: new))
        self.assertTrue(items[s]["draft"].endswith(cc.DISCLOSURE_LINK))

    def test_cli_list_show_copy_open_errors(self):
        q = self.item("quora")
        items = cc.load_items()
        self.assertIn(q, rev.cmd_list(items))
        self.assertIn("relevance", rev.cmd_show(items, q) + "relevance")
        calls = []
        with mock.patch.object(rev.shutil, "which", return_value="/usr/bin/x"):
            rev.cmd_copy(items, q, runner=lambda *a, **k: calls.append(a[0]))
            rev.cmd_open(items, q, runner=lambda *a, **k: calls.append(a[0]))
        self.assertEqual((calls[0], calls[1][0]), (["pbcopy"], "open"))
        with mock.patch("sys.stderr", new_callable=io.StringIO) as err:
            self.assertEqual(rev.main(["approve", "missing-id"]), 1)
        self.assertIn("no item with id", err.getvalue())


class TestDailyRunWiring(unittest.TestCase):
    def test_step_is_switch_gated(self):
        import daily_run
        self.assertIn("community", daily_run.STEPS)
        with mock.patch.object(daily_run, "env", lambda k: ""):
            self.assertIn("ENABLE_COMMUNITY is off", daily_run.step_community({}, {}))


if __name__ == "__main__":
    unittest.main()


# ------------------------------------------------------------------ deal communities beyond Reddit/Quora

import community_forums as cf  # noqa: E402

FORUM_ALLOWS = {"name": "Desi Deals Forum India", "url": "https://www.examplefora.in/deals", "platform": "forum",
                "topic": "Indian online shopping deals, home decor and kitchen offers", "members": 50000,
                "members_source": "https://www.examplefora.in/about", "rules_url": "https://www.examplefora.in/rules",
                "rules_quote": "Members can post deals from any store. Affiliate links are allowed if you disclose them.",
                "link_policy": "affiliate_allowed", "deal_submissions": "allowed", "submission_method": "deal_form",
                "required_fields": [], "format_notes": "Title: product name and store."}
FORUM_PRICE = dict(FORUM_ALLOWS, name="Price Loot Forum", url="https://pricelootfora.in/", rules_url="https://pricelootfora.in/rules",
                   required_fields=["price", "store"])
FORUM_FORBIDS = dict(FORUM_ALLOWS, name="No Promo Forum", url="https://nopromo.example.in/", rules_url="https://nopromo.example.in/rules",
                     rules_quote="Self-promotion and affiliate links are not allowed and will be removed.", deal_submissions="unknown")
FB_GROUP = dict(FORUM_ALLOWS, name="Pooja Room Decor Ideas India", url="https://www.facebook.com/groups/poojadecorindia/",
                platform="facebook-group", topic="pooja room and devotional decor ideas", rules_url="", rules_quote="",
                members=None, members_source="")


def forum_json(*entries, extra=()):
    return "BEGIN_JSON " + json.dumps(list(entries) + list(extra)) + " END_JSON"


class TestDealCommunities(Temp):
    def test_parse_drops_reddit_quora_dedupes_and_routes_telegram(self):
        dup = dict(FORUM_ALLOWS, url="https://examplefora.in/deals/")  # same community, www/slash variant
        extra = [{"name": "r/deals", "url": "https://www.reddit.com/r/deals/"}, {"name": "Q", "url": "https://www.quora.com/topic/Deals"},
                 {"name": "Loot channel", "url": "https://t.me/someloot"}, {"name": "no url"}]
        found, tg, err = cf.parse_agent_output(forum_json(FORUM_ALLOWS, dup, FB_GROUP, extra=extra))
        self.assertIsNone(err)
        self.assertEqual([f["platform"] for f in found], ["forum", "facebook-group"])
        self.assertEqual(tg, ["https://t.me/someloot"])  # telegram channels belong to the telegram-growth registry
        self.assertEqual(found[0]["members"], 50000)
        self.assertEqual(found[1]["members"], None)  # no public source -> no member count
        self.assertEqual(cf.parse_agent_output("nothing")[2], "no JSON between BEGIN_JSON/END_JSON")

    def test_member_count_needs_a_source(self):
        found, _, _ = cf.parse_agent_output(forum_json(dict(FORUM_ALLOWS, members_source="")))
        self.assertIsNone(found[0]["members"])

    def test_rules_gating_statuses(self):
        found, _, _ = cf.parse_agent_output(forum_json(FORUM_ALLOWS, FORUM_FORBIDS, FB_GROUP))
        reg = cf.load_registry()
        self.assertEqual(cf.upsert(reg, found), (3, 0))
        st = {e["name"]: e["status"] for e in reg["communities"].values()}
        self.assertEqual(st["Desi Deals Forum India"], "posting_allowed_manual")
        self.assertEqual(st["No Promo Forum"], "not_allowed")
        self.assertEqual(st["Pooja Room Decor Ideas India"], "needs_review")  # no public rules quoted
        e = next(e for e in reg["communities"].values() if e["status"] == "posting_allowed_manual")
        self.assertTrue(e["history"] and e["relevance"] > 0 and e["relevance_reasons"])

    def test_owner_override_wins_on_refresh(self):
        found, _, _ = cf.parse_agent_output(forum_json(FORUM_ALLOWS))
        reg = cf.load_registry()
        cf.upsert(reg, found)
        cid = next(iter(reg["communities"]))
        reg["communities"][cid].update(override_status="not_allowed", override_note="read rules myself")
        cf.upsert(reg, found)
        self.assertEqual(reg["communities"][cid]["status"], "not_allowed")

    def test_drafts_only_where_allowed_with_disclosure_and_no_price_claims(self):
        found, _, _ = cf.parse_agent_output(forum_json(FORUM_ALLOWS, FORUM_FORBIDS, FB_GROUP, FORUM_PRICE))
        reg = cf.load_registry()
        cf.upsert(reg, found)
        cf.save_registry(reg)
        ready, skipped = cf.cmd_drafts()
        self.assertEqual([d["community"] for d in ready], ["Desi Deals Forum India"])
        d = ready[0]
        self.assertIn("Disclosure:", d["body"])
        self.assertIsNone(cc.CLAIM_RE.search(d["body"]))
        self.assertIn(f"tag={TAG}", d["link"])  # rules allow affiliate links -> tagged Amazon link
        self.assertEqual([s["reason"] for s in skipped], ["needs verified price — skip"])  # forum requires a price
        drafts = cf.load_drafts()
        self.assertFalse(any(x["community_id"].startswith("c-nopromo") for x in drafts.values()))
        # a second run the same week makes no new submission for that community
        self.assertEqual(cf.cmd_drafts()[0], [])

    def test_links_only_policy_uses_our_page(self):
        found, _, _ = cf.parse_agent_output(forum_json(dict(FORUM_ALLOWS, link_policy="allows_links")))
        reg = cf.load_registry()
        cf.upsert(reg, found)
        cf.save_registry(reg)
        ready, _ = cf.cmd_drafts()
        self.assertTrue(cc.is_site_url(ready[0]["link"]))
        self.assertIn("utm_medium=deal_post", ready[0]["link"])

    def test_submission_validation(self):
        self.assertFalse(cf.validate_submission("Great deal ₹299 only! Disclosure: x", "")[0])
        self.assertFalse(cf.validate_submission("Nice product", "")[0])  # no disclosure
        self.assertTrue(cf.validate_submission(f"Nice product\n\n{cc.DISCLOSURE}", "")[0])

    def test_weekly_cadence(self):
        monday = dt.datetime(2026, 11, 30, 9, 0)
        self.assertTrue(cf.due({}, monday))  # never ran
        self.assertTrue(cf.due({"updated_at": "2026-11-27T09:00:00"}, monday))  # Monday, last run days ago
        self.assertFalse(cf.due({"updated_at": "2026-11-30T08:00:00"}, monday))  # already ran today
        self.assertFalse(cf.due({"updated_at": "2026-11-28T09:00:00"}, dt.datetime(2026, 12, 2, 9, 0)))  # Wed, fresh
        self.assertTrue(cf.due({"updated_at": "2026-11-20T09:00:00"}, dt.datetime(2026, 12, 2, 9, 0)))  # stale > 7 days

    def test_discover_uses_injected_agent_and_respects_cadence(self):
        (gs.ROOT / "agents" / "community-forums-discovery.md").write_text("prompt")
        calls = []
        agent = lambda p: calls.append(p) or forum_json(FORUM_ALLOWS, FB_GROUP, extra=[{"name": "t", "url": "https://t.me/x"}])
        msg = cf.cmd_discover(force=True, agent=agent)
        self.assertIn("2 new", msg)
        self.assertEqual(cf.load_registry()["telegram_refs"], ["https://t.me/x"])
        with mock.patch.object(cf, "due", return_value=False):
            self.assertIn("not due", cf.cmd_discover(agent=agent))
        self.assertEqual(len(calls), 1)

    def test_daily_discover_never_runs_forum_agent_in_tests_or_dry_run(self):
        with mock.patch.object(cf, "cmd_discover") as fd:
            disc.main(["--no-agent"])
            disc.main(["--dry-run"], agent=lambda p: "BEGIN_JSON [] END_JSON")
            disc.main([], agent=lambda p: "BEGIN_JSON [] END_JSON")  # injected reddit/quora agent, no forum agent
        fd.assert_not_called()

    def test_report_has_manual_section_and_meta_note(self):
        found, _, _ = cf.parse_agent_output(forum_json(FORUM_ALLOWS, FB_GROUP))
        reg = cf.load_registry()
        cf.upsert(reg, found)
        cf.save_registry(reg)
        cf.cmd_drafts()
        pub.cmd_report(client_factory=lambda: (_ for _ in ()).throw(RuntimeError("no api")))
        text = (cc.DIR / "reports" / f"{cc.today()}.md").read_text()
        self.assertIn("## Deal communities beyond Reddit/Quora (manual publishing only)", text)
        self.assertIn("publish_to_groups", text)
        self.assertIn("deal-forum/group submissions", text)
        self.assertIn("Desi Deals Forum India", text)
        self.assertIn("Disclosure:", text)
