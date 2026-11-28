"""Telegram growth module: discovery parsing, Bot API qualification, registry/statuses, approval, permissions,
slot publishing gates, outreach (mock SMTP/IMAP), stats/priority, report + owner DM. No network, no real sends."""
import datetime as dt
import email
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import gs_common as gs  # noqa: E402
import telegram_growth as tg  # noqa: E402
import telegram_growth_publish as tgp  # noqa: E402
import telegram_growth_outreach as tgo  # noqa: E402

AT = dt.datetime(2026, 12, 1, 20, 5)


def products():
    return [{"asin": f"B0TEST000{i}", "title": f"Pigeon Electric Kettle Model {i} 1.5 L", "category": "Home & Kitchen",
             "blurb": "x", "store": "amazon", "_stars": 4.3, "_available": True} for i in range(6)]


def agent_out(items):
    return "notes BEGIN_JSON " + json.dumps(items) + " END_JSON"


class Fake:
    """Scripted Bot API: method -> result or TgError; records calls (never touches the network)."""

    def __init__(self, **results):
        self.results, self.calls = results, []

    def __call__(self, method, params=None, **kw):
        self.calls.append((method, params or {}))
        r = self.results.get(method)
        if isinstance(r, Exception):
            raise r
        return r(params) if callable(r) else r


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        (self.tmp / "data" / "history").mkdir(parents=True)
        self.envs = {"TELEGRAM_BOT_TOKEN": "123:SECRET", "TELEGRAM_CHANNEL": "@goingsocial", "AMAZON_TRACKING_ID": "formlessrealm-21"}
        self.p = [mock.patch.object(gs, "DATA", self.tmp / "data"), mock.patch.object(gs, "LOGS", self.tmp / "logs"),
                  mock.patch.object(tg, "DIR", self.tmp / "data" / "telegram-growth"),
                  mock.patch.object(gs, "env", lambda k, d="": self.envs.get(k, d))]
        for x in self.p:
            x.start()
        gs.save_json(self.tmp / "data" / "products.json", products())

    def tearDown(self):
        for x in self.p:
            x.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def chan(self, u="deals_india", status="approved_for_publishing", **kw):
        reg = tg.load_registry()
        reg[u] = tg.new_channel(u, title=kw.pop("title", "Deals India Kitchen Offers"), **kw)
        reg[u]["status"] = status
        if status == "approved_for_publishing":
            reg[u]["approval"] = {"basis": "admin-authorized", "by": "owner", "at": "2026-11-30T10:00:00", "campaign": "growth"}
        tg.save_registry(reg)
        return reg


class TestDiscovery(Base):
    def test_parse_validates_dedupes_and_requires_evidence(self):
        items = [
            {"username": "@Deals_India", "title": "Deals India", "evidence_url": "https://t.me/s/deals_india",
             "promo_policy": {"kind": "paid", "quote": "Paid promotion: DM", "url": "https://t.me/s/deals_india"},
             "contact": {"email": "ads@example.com", "telegram": "@deals_ads"},
             "paid_placement": {"price": 500, "currency": "INR", "booking": "DM admin", "quote": "₹500 per post",
                                "evidence_url": "https://t.me/s/deals_india"}},
            {"username": "t.me/deals_india", "title": "dup", "evidence_url": "https://t.me/s/deals_india"},
            {"username": "goingsocial", "title": "own", "evidence_url": "https://t.me/s/goingsocial"},
            {"username": "no_evidence", "title": "x"},
            {"username": "loot_offers", "title": "Loot", "evidence_url": "https://tgstat.com/x",
             "promo_policy": {"kind": "allowed", "quote": "", "url": ""}, "contact": {"email": "not-an-email"}},
            {"username": "ab", "evidence_url": "https://t.me/s/ab"},
        ]
        out, err = tg.parse_discovery(agent_out(items), known=set())
        self.assertIsNone(err)
        self.assertEqual([c["username"] for c in out], ["deals_india", "loot_offers"])
        self.assertEqual(out[0]["contact"]["email"], "ads@example.com")
        self.assertEqual(out[0]["contact"]["telegram"], "deals_ads")
        self.assertEqual(out[0]["paid_placement"]["price"], 500)
        self.assertEqual(out[1]["promo_policy"], {"kind": "unknown"})  # policy without quote+url is not recorded
        self.assertEqual(out[1]["contact"], {})
        self.assertEqual(tg.parse_discovery("nothing", set())[0], [])

    def test_run_discovery_adds_channels_as_discovered(self):
        n = tg.run_discovery(agent=lambda p: agent_out([{"username": "kitchen_deals", "title": "K",
                                                          "evidence_url": "https://t.me/s/kitchen_deals"}]))
        reg = tg.load_registry()
        self.assertEqual(n, 1)
        self.assertEqual(reg["kitchen_deals"]["status"], "discovered")
        self.assertEqual(reg["kitchen_deals"]["history"][0]["actor"], "auto")


class TestQualification(Base):
    def test_member_count_and_policy_status(self):
        reg = self.chan("deals_india", status="discovered",
                        promo_policy={"kind": "admin_approval", "quote": "contact admin for promotion", "url": "https://t.me/s/x"})
        call = Fake(getChat={"title": "Deals India", "description": "Amazon Flipkart loot deals for India", "type": "channel"},
                    getChatMemberCount=12345)
        ch = tg.qualify("deals_india", reg, call)
        self.assertEqual(ch["subscribers"]["count"], 12345)
        self.assertEqual(ch["subscribers"]["source"], "bot_api.getChatMemberCount")
        self.assertEqual(ch["status"], "admin_approval_required")
        self.assertGreaterEqual(ch["relevance"]["score"], 60)

    def test_unknown_count_is_never_estimated(self):
        reg = self.chan("deals_india", status="discovered")
        call = Fake(getChat={"title": "T", "type": "channel"}, getChatMemberCount=tg.TgError(400, "chat not found"))
        ch = tg.qualify("deals_india", reg, call)
        self.assertIsNone(ch["subscribers"]["count"])
        self.assertEqual(ch["subscribers"]["source"], "unavailable")
        self.assertEqual(ch["status"], "needs_review")


class TestRegistryAndApproval(Base):
    def test_status_history_and_invalid_status(self):
        reg = self.chan("deals_india", status="needs_review")
        tg.set_status(reg, "deals_india", "promotion_allowed", "owner", "saw pinned rules")
        h = reg["deals_india"]["history"][-1]
        self.assertEqual((h["from"], h["to"], h["actor"]), ("needs_review", "promotion_allowed", "owner"))
        with self.assertRaises(ValueError):
            tg.set_status(reg, "deals_india", "published", "owner")

    def test_approve_requires_authorization_basis(self):
        self.chan("deals_india", status="promotion_allowed")
        with self.assertRaises(SystemExit):
            tg.approve("deals_india", "")
        ch = tg.approve("deals_india", "admin-authorized", by="owner", note="admin said yes on 1 Dec")
        self.assertEqual(ch["status"], "approved_for_publishing")
        self.assertEqual(ch["approval"]["basis"], "admin-authorized")
        self.chan("nope_channel", status="not_allowed")
        with self.assertRaises(SystemExit):
            tg.approve("nope_channel", "owner")

    def test_cli_cannot_set_approved_directly(self):
        self.chan("deals_india", status="needs_review")
        with self.assertRaises(SystemExit):
            tg.main(["set-status", "deals_india", "approved_for_publishing"])


class TestPermissions(Base):
    def test_admin_with_post_rights_required(self):
        reg = self.chan()
        ok = Fake(getMe={"id": 9, "username": "gsbot"}, getChatMember={"status": "administrator", "can_post_messages": True})
        self.assertTrue(tg.check_permissions("deals_india", reg, ok)["ok"])
        no_post = Fake(getMe={"id": 9}, getChatMember={"status": "administrator", "can_post_messages": False})
        self.assertFalse(tg.check_permissions("deals_india", reg, no_post)["ok"])
        member = Fake(getMe={"id": 9}, getChatMember={"status": "member"})
        self.assertFalse(tg.check_permissions("deals_india", reg, member)["ok"])
        err = Fake(getMe={"id": 9}, getChatMember=tg.TgError(400, "member list is inaccessible"))
        self.assertFalse(tg.check_permissions("deals_india", reg, err)["ok"])


class TestDrafts(Base):
    def test_utm_disclosure_and_no_claims(self):
        reg = self.chan()
        text = tg.make_draft("deals_india", reg)
        self.assertIn("utm_source=telegram_deals_india", text)
        self.assertIn("utm_medium=partner", text)
        self.assertIn("utm_campaign=growth", text)
        self.assertIn("/home-kitchen.html", text)  # audience match from title
        self.assertIn(tg.DISCLOSURE, text)
        self.assertEqual(tg.violations(text), [])
        self.assertTrue(tg.violations("Hurry! 70% off, lowest price ₹299, rated 4.5 stars"))

    def test_no_repeat_and_excluded_products(self):
        reg = self.chan()
        drafts = {}
        texts = []
        for i in range(3):
            t = tg.make_draft("deals_india", reg, drafts=drafts, rng=__import__("random").Random(i))
            self.assertIsNotNone(t)
            drafts[f"d{i}"] = {"username": "deals_india", "text": t}
            texts.append(t)
        self.assertEqual(len(set(texts)), 3)
        self.assertEqual(sorted(tg.template_of(t) for t in texts), [0, 1, 2])  # rotation: no template repeated
        # 4th: never the same template as either of the last two posts
        fourth = tg.make_draft("deals_india", reg, drafts=drafts, rng=__import__("random").Random(9))
        self.assertNotIn(tg.template_of(fourth), {tg.template_of(texts[-1]), tg.template_of(texts[-2])})
        # identical recent text -> refused (near-duplicate guard)
        same = {f"s{i}": {"username": "deals_india", "text": tg.TEMPLATES[i].format(picks="", url="u", disclosure=tg.DISCLOSURE)}
                for i in range(3)}
        self.assertIsNone(tg.make_draft("deals_india", reg, products=[], drafts=same))
        t = tg.make_draft("deals_india", reg, drafts={}, exclude_keys={f"B0TEST000{i}" for i in range(6)})
        self.assertNotIn("Kettle Model", t)

    def test_partner_tag_direct_links(self):
        reg = self.chan()
        reg["deals_india"]["amazon_tag"] = "gspartner-21"
        t = tg.make_draft("deals_india", reg, drafts={}, direct_links=True)
        self.assertIn("amazon.in/dp/B0TEST000", t)
        self.assertIn("tag=gspartner-21", t)
        reg["deals_india"]["amazon_tag"] = "bad tag"
        self.assertNotIn("amazon.in/dp/", tg.make_draft("deals_india", reg, drafts={}, direct_links=True))


class TestBotApi(Base):
    def test_429_retry_after_then_success_and_token_never_in_errors(self):
        responses = [urllib.error.HTTPError("u", 429, "Too Many", {}, io.BytesIO(json.dumps(
            {"ok": False, "error_code": 429, "description": "Too Many Requests", "parameters": {"retry_after": 7}}).encode())),
            io.BytesIO(json.dumps({"ok": True, "result": {"id": 1}}).encode())]
        slept = []

        def opener(req, timeout=30):
            r = responses.pop(0)
            if isinstance(r, Exception):
                raise r
            return r  # BytesIO is already a context manager
        self.assertEqual(tg.tg_call("getMe", opener=opener, sleep=slept.append), {"id": 1})
        self.assertEqual(slept, [7.0])
        bad = lambda req, timeout=30: (_ for _ in ()).throw(urllib.error.HTTPError(
            "https://api.telegram.org/bot123:SECRET/getMe", 401, "x", {}, io.BytesIO(b'{"ok":false,"error_code":401,"description":"Unauthorized"}')))
        with self.assertRaises(tg.TgError) as cm:
            tg.tg_call("getMe", opener=bad, sleep=lambda s: None)
        self.assertNotIn("SECRET", str(cm.exception))


class TestPublishing(Base):
    def ok_call(self):
        return Fake(getMe={"id": 9}, getChatMember={"status": "administrator", "can_post_messages": True},
                    sendMessage=lambda p: {"message_id": 42, "chat": {"username": p["chat_id"].lstrip("@")}})

    def test_disabled_by_default(self):
        self.chan()
        call = self.ok_call()
        res = tgp.publish(at=AT, call=call)
        self.assertEqual(res[0]["result"], "blocked")
        self.assertNotIn("sendMessage", [c[0] for c in call.calls])

    def test_publishes_only_approved_with_permission_and_records_link(self):
        self.envs["ENABLE_TELEGRAM_PROMOTION"] = "1"
        self.envs["TELEGRAM_PROMO_OWN_DAILY"] = "0"
        self.chan("deals_india")
        self.chan("other_deals", status="promotion_allowed")
        call = self.ok_call()
        res = tgp.publish(at=AT, call=call)
        pub = [r for r in res if r["result"] == "published"]
        self.assertEqual([r["username"] for r in pub], ["deals_india"])
        self.assertEqual(pub[0]["link"], "https://t.me/deals_india/42")
        sent = [c for c in call.calls if c[0] == "sendMessage"]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][1]["chat_id"], "@deals_india")

    def test_permission_failure_blocks(self):
        self.envs.update({"ENABLE_TELEGRAM_PROMOTION": "1", "TELEGRAM_PROMO_OWN_DAILY": "0"})
        self.chan()
        call = Fake(getMe={"id": 9}, getChatMember={"status": "member"}, sendMessage={"message_id": 1})
        res = tgp.publish(at=AT, call=call)
        self.assertEqual(res[0]["result"], "blocked")
        self.assertIn("not an admin", res[0]["reason"])

    def test_cooldown_and_caps(self):
        self.envs.update({"ENABLE_TELEGRAM_PROMOTION": "1", "TELEGRAM_PROMO_OWN_DAILY": "0"})
        self.chan()
        tgp.publish(at=AT, call=self.ok_call())
        res = tgp.publish(at=AT + dt.timedelta(hours=2), call=self.ok_call())
        self.assertEqual(res[0]["result"], "blocked")
        self.assertIn("cap", res[0]["reason"])
        res = tgp.publish(at=AT + dt.timedelta(hours=20), call=self.ok_call())  # next day but < 24 h
        self.assertIn("cooldown", res[0]["reason"])
        res = tgp.publish(at=AT + dt.timedelta(hours=25), call=self.ok_call())
        self.assertEqual(res[0]["result"], "published")
        self.envs["TELEGRAM_PROMO_DAILY_CAP"] = "0"
        self.chan("second_ch")
        res = tgp.publish(at=AT + dt.timedelta(days=5), call=self.ok_call())
        self.assertIn("global daily cap", res[0]["reason"])

    def test_own_channel_capped_and_skips_products_posted_today(self):
        self.envs["ENABLE_TELEGRAM_PROMOTION"] = "1"
        gs.save_json(self.tmp / "data" / "history" / "telegram-times.json",
                     {f"B0TEST000{i}": {"at": f"{AT.date()}T08:00"} for i in range(6)})
        call = self.ok_call()
        res = tgp.publish(at=AT, call=call)
        pub = [r for r in res if r["result"] == "published"]
        self.assertEqual([r["username"] for r in pub], ["goingsocial"])
        text = [c for c in call.calls if c[0] == "sendMessage"][0][1]["text"]
        self.assertNotIn("Kettle Model", text)
        res = tgp.publish(at=AT + dt.timedelta(hours=2), call=self.ok_call())
        self.assertEqual(res[0]["result"], "blocked")  # own channel max 1/day
        self.assertIn("cap", res[0]["reason"])

    def test_slots_are_idempotent(self):
        self.envs.update({"ENABLE_TELEGRAM_PROMOTION": "1", "TELEGRAM_PROMO_OWN_DAILY": "0", "TELEGRAM_PROMO_TIMES": "11:00,20:00"})
        self.chan()
        self.assertIsNone(tgp.slots(at=dt.datetime(2026, 12, 1, 9, 0), call=self.ok_call()))  # no slot due
        first = tgp.slots(at=AT, call=self.ok_call())
        self.assertEqual([r["result"] for r in first], ["published"])
        self.assertIsNone(tgp.slots(at=AT + dt.timedelta(minutes=30), call=self.ok_call()))  # same slot: already done
        ledger = gs.load_json(tg.DIR / "slot-ledger.json", {})
        self.assertIn("2026-12-01 20:00", ledger)
        self.assertIsNone(tgp.slots(at=dt.datetime(2026, 12, 1, 23, 30), call=self.ok_call()))  # past window

    def test_slots_disabled_write_no_ledger(self):
        self.chan()
        self.assertEqual(tgp.slots(at=AT, call=self.ok_call()), [])
        self.assertEqual(gs.load_json(tg.DIR / "slot-ledger.json", {}), {})


class FakeSMTP:
    sent = []

    def __init__(self, host, port):
        self.host = host

    def login(self, u, p):
        pass

    def send_message(self, m):
        FakeSMTP.sent.append(m)

    def quit(self):
        pass


class TestOutreach(Base):
    def setUp(self):
        super().setUp()
        FakeSMTP.sent = []
        self.envs.update({"ENABLE_TELEGRAM_OUTREACH": "1", "OUTREACH_SMTP_HOST": "smtp.example.com",
                          "OUTREACH_SMTP_USER": "me@example.com", "OUTREACH_SMTP_PASS": "pw", "OUTREACH_FROM_NAME": "GSD"})

    def invited(self, u="deals_india", email_="ads@deals.example"):
        return self.chan(u, status="admin_approval_required",
                         promo_policy={"kind": "admin_approval", "quote": "For promotion email us", "url": "https://t.me/s/" + u},
                         contact={"email": email_})

    def test_only_publicly_invited_channels_with_email(self):
        self.invited()
        self.chan("no_invite", status="needs_review", contact={"email": "x@y.example"})
        self.chan("tg_only", status="admin_approval_required",
                  promo_policy={"kind": "admin_approval", "quote": "DM", "url": "https://t.me/s/tg_only"}, contact={"telegram": "tg_admin"})
        msg = tgo.run(at=AT, smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 1, msg)
        m = FakeSMTP.sent[0]
        self.assertEqual(m["To"], "ads@deals.example")
        body = m.get_content()
        for s in ("Going Social Deals", tg.gs.SITE_URL, "rate card", 'reply "no"'):
            self.assertIn(s, body)
        reg = tg.load_registry()
        self.assertEqual(reg["deals_india"]["outreach"]["state"], "contacted")
        self.assertTrue(reg["deals_india"]["outreach"]["history"][-1]["message_id"])
        # telegram-only contact gets a one-tap link for the owner, not an automated message
        self.assertTrue(tg.telegram_one_tap("tg_only", reg).startswith("https://t.me/tg_admin?text="))

    def test_followup_once_after_7_days_and_cap(self):
        self.invited()
        tgo.run(at=AT, smtp_factory=FakeSMTP)
        tgo.run(at=AT + dt.timedelta(days=3), smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 1)  # too early
        reg = tg.load_registry()  # make the initial look 8 days old
        reg["deals_india"]["outreach"]["history"][-1]["at"] = (AT - dt.timedelta(days=8)).isoformat()
        tg.save_registry(reg)
        tgo.run(at=AT, smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 2)
        self.assertEqual(FakeSMTP.sent[1]["In-Reply-To"], FakeSMTP.sent[0]["Message-ID"])
        tgo.run(at=AT + dt.timedelta(days=30), smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 2)  # never a third
        self.envs["OUTREACH_DAILY_CAP"] = "1"
        for i in range(3):
            self.invited(f"chan_{i}x", f"a{i}@d.example")
        tgo.run(at=AT + dt.timedelta(days=40), smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 3)

    def test_disabled_or_unconfigured(self):
        self.invited()
        self.envs["ENABLE_TELEGRAM_OUTREACH"] = "0"
        self.assertIn("skipped", tgo.run(at=AT, smtp_factory=FakeSMTP))
        self.envs.update({"ENABLE_TELEGRAM_OUTREACH": "1", "OUTREACH_SMTP_PASS": ""})
        self.assertIn("NOT_CONFIGURED", tgo.run(at=AT, smtp_factory=FakeSMTP))
        self.assertEqual(FakeSMTP.sent, [])

    def test_reply_detection_stops_outreach(self):
        self.invited()
        tgo.run(at=AT, smtp_factory=FakeSMTP)
        mid = FakeSMTP.sent[0]["Message-ID"]
        reply = email.message.EmailMessage()
        reply["From"], reply["In-Reply-To"] = "ads@deals.example", mid
        reply.set_content("Hi, our rate is 800 INR per post.\n> original")
        decline = email.message.EmailMessage()
        decline["References"] = mid
        decline.set_content("No thanks")

        class Box:
            def __init__(self, h, p): pass
            def login(self, u, p): pass
            def select(self, *a, **k): pass
            def search(self, *a): return "OK", [b"1"]
            def fetch(self, n, what): return "OK", [(b"1", bytes(reply))]
            def logout(self): pass
        self.assertIn("1", tgo.check_replies(imap_factory=Box))
        reg = tg.load_registry()
        self.assertEqual(reg["deals_india"]["outreach"]["state"], "replied")
        self.assertIn("800 INR", reg["deals_india"]["outreach"]["history"][-1]["snippet"])
        tgo.run(at=AT + dt.timedelta(days=10), smtp_factory=FakeSMTP)
        self.assertEqual(len(FakeSMTP.sent), 1)  # never re-contacted after a reply
        self.assertEqual(tgo.classify_reply(decline.get_content()), "declined")


class TestStatsReport(Base):
    def test_priority_uses_actual_data_then_relevance(self):
        reg = self.chan("a_channel")
        reg = self.chan("b_channel")
        reg["a_channel"]["relevance"] = {"score": 90}
        reg["b_channel"]["relevance"] = {"score": 40}
        stats = {"a_channel": {}, "b_channel": {"visits_per_post": 12.0, "commission_per_post": None}}
        self.assertGreater(tg.priority(reg["b_channel"], stats), tg.priority(reg["a_channel"], stats))
        self.assertEqual(tg.priority(reg["a_channel"], {}), 90)

    def test_commissions_only_from_earnings_log(self):
        reg = self.chan("deals_india")
        reg["deals_india"]["amazon_tag"] = "gspartner-21"
        tg.save_registry(reg)
        (self.tmp / "data" / "earnings-log.csv").write_text(
            "month,network,channel_tag,clicks,orders,gross_sales_inr,commission_pending_inr,commission_approved_inr,commission_paid_inr,notes,campaign\n"
            "2026-12,amazon,gspartner-21,40,2,3000,0,105,0,,\n2026-12,amazon,formlessrealm-21,10,0,0,0,0,0,,\n")
        rows = tg.commissions_by_channel(tg.load_registry())
        self.assertEqual(list(rows), ["deals_india"])
        st = tg.channel_stats(tg.load_registry())
        self.assertEqual(st["deals_india"]["commission_inr"], 105.0)

    def test_report_and_owner_dm_never_public(self):
        reg = self.chan("deals_india", status="admin_approval_required", contact={"telegram": "deals_ads"},
                        promo_policy={"kind": "admin_approval", "quote": "q", "url": "https://t.me/s/deals_india"})
        path = tg.report(day=AT.date())
        text = path.read_text()
        for s in ("Telegram growth report", "Telegram inquiries to send yourself", "https://t.me/deals_ads?text=",
                  "unavailable (Umami not configured", "no channel" if False else "Errors and blocked attempts"):
            self.assertIn(s, text)
        self.assertNotIn("123:SECRET", text)
        gs.save_json(self.tmp / "data" / "state.json", {"owner_chat_id": 555})
        call = Fake(sendMessage={"message_id": 1})
        self.assertEqual(tg.dm_owner(text, call=call), "sent to owner")
        self.assertEqual(call.calls[0][1]["chat_id"], 555)
        gs.save_json(self.tmp / "data" / "state.json", {})
        call2 = Fake(sendMessage={"message_id": 1})
        self.assertIn("no owner chat id", tg.dm_owner(text, call=call2))
        self.assertEqual(call2.calls, [])

    def test_daily_step_gated_and_dry_run_offline(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            tg.daily(dry_run=False, agent=lambda p: self.fail("agent must not run"))
        self.assertIn("skipped", out.getvalue())
        self.envs["ENABLE_TELEGRAM_GROWTH"] = "1"
        call = Fake()
        with mock.patch("sys.stdout", io.StringIO()):
            tg.daily(dry_run=True, agent=lambda p: self.fail("agent must not run"), call=call)
        self.assertEqual(call.calls, [])
        self.assertTrue((tg.DIR / "reports" / f"{dt.date.today()}.md").exists())

    def test_daily_run_has_step_and_wrapper_calls_slots(self):
        src = (ROOT / "scripts" / "daily_run.py").read_text()
        self.assertIn('"telegram_growth"', src)
        self.assertIn('env("ENABLE_TELEGRAM_GROWTH") != "1"', src)
        sh = (ROOT / "scripts" / "run_scheduled_post.sh").read_text()
        self.assertIn("telegram_growth_publish.py slots ||", sh)


if __name__ == "__main__":
    unittest.main()
