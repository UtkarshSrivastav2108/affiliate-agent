"""Blogger writer: checks, daily ramp, one search per post, share per run, our links only. No network, no Claude."""
import datetime as dt
import json
import sys
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import blogger_writer as bw  # noqa: E402
import gs_common as gs  # noqa: E402

HI = "यह एक लंबा हिंदी वाक्य है जो लेख को भरता है और पढ़ने वालों को साफ़ जानकारी देता है। "


def good_post(title="Mahadev painting for living room: सही साइज़ कैसे चुनें"):
    sec = "".join(f"<h2>हिस्सा {i}</h2><p>{HI * 12}</p>" for i in range(3))
    faq = "<h2>अक्सर पूछे जाने वाले सवाल</h2><h3>कौन सी दीवार?</h3><p>पूर्व या उत्तर, मान्यता है।</p>"
    return {"title": title, "labels": ["mahadev painting", "घर की सजावट", "शिव"], "html": sec + faq}


def test_validate_accepts_good_and_rejects_bad():
    q = "mahadev painting for living room"
    assert bw.validate(good_post(), q, set()) == []
    bad = good_post(); bad["html"] += "<p>कीमत सिर्फ ₹499</p>"
    assert any("banned" in e for e in bw.validate(bad, q, set()))
    link = good_post(); link["html"] += '<p>see https://amazon.in</p>'
    assert "contains a link" in bw.validate(link, q, set())
    short = good_post(); short["html"] = "<h2>a</h2><p>छोटा</p>"
    assert any("words" in e for e in bw.validate(short, q, set()))
    assert "title misses the search words" in bw.validate(good_post("घर के लिए सुंदर शिव जी की तस्वीर चुनें आसान तरीका"), q, set())
    assert "title already used" in bw.validate(good_post(), q, {good_post()["title"].lower()})
    scr = good_post(); scr["html"] += "<script>x</script>"
    assert any(e.startswith("tags") for e in bw.validate(scr, q, set()))


def test_daily_cap_ramps_4_7_10():
    first = dt.date(2026, 12, 2)
    log = [{"date": first.isoformat(), "status": "published"}]
    assert bw.daily_cap([], first) == 4
    assert bw.daily_cap(log, first + dt.timedelta(days=6)) == 4
    assert bw.daily_cap(log, first + dt.timedelta(days=7)) == 7
    assert bw.daily_cap(log, first + dt.timedelta(days=30)) == 10
    assert bw.daily_cap([{"date": "2026-11-01", "status": "rejected"}], first) == 4, "rejections do not start the ramp"


def test_topics_skip_used_searches():
    km = {"clusters": [{"id": "shiv-murti-ghar", "priority": "high", "queries": ["a q", "b q"]},
                       {"id": "kettle", "priority": "high", "queries": ["c q"]}]}
    t = [q for q, _ in bw.topics(km, [{"query": "a q"}])]
    assert t == ["b q", "c q"] or t == ["c q", "b q"]
    assert "a q" not in t


def test_run_posts_its_share_with_our_links(tmp_path):
    log = tmp_path / "log.json"
    posted = []
    env = {"BLOGGER_BLOG_ID": "1", "BLOGGER_CLIENT_ID": "c", "BLOGGER_CLIENT_SECRET": "s", "BLOGGER_REFRESH_TOKEN": "r"}
    titles = iter([f"Mahadev painting for living room: सही साइज़ {i}" for i in range(20)])
    ask = lambda text: json.dumps(good_post(next(titles)), ensure_ascii=False)
    km = {"clusters": [{"id": "shiva-painting-living-room", "priority": "high", "queries": [
        "mahadev painting for living room", "mahadev painting living room ideas", "mahadev painting room big",
        "mahadev painting for living room wall", "mahadev painting for living room size"], "products": [],
        "target": "/guides/shiva-paintings-for-home.html", "target_status": "existing"}]}
    with mock.patch.object(bw, "LOG", log), mock.patch.object(gs, "env", lambda k, d="": env.get(k, d)), \
            mock.patch.object(bw.gs, "load_json", side_effect=lambda p, d=None: km if p == bw.KEYWORDS else
                              (json.loads(Path(p).read_text()) if Path(p).exists() else d)):
        bw.run(today=dt.date(2026, 12, 2), ask=ask, pub=lambda t, b, l: posted.append((t, b, l)) or f"https://b/{len(posted)}",
               runs_left=2)
    assert len(posted) == 2, "cap 4 on day 1, two runs left -> 2 now"
    body = posted[0][1]
    assert "goingsocial-deals.netlify.app/guides/shiva-paintings-for-home.html" in body
    assert "amazon" not in body.lower() and "#ad" in body
    data = json.loads(log.read_text())
    assert [e["status"] for e in data] == ["published", "published"]
    assert len({e["query"] for e in data}) == 2, "one search per post"


def test_claude_down_stops_the_run_and_keeps_the_topics(tmp_path):
    log, calls = tmp_path / "log.json", []
    env = {"BLOGGER_BLOG_ID": "1", "BLOGGER_CLIENT_ID": "c", "BLOGGER_CLIENT_SECRET": "s", "BLOGGER_REFRESH_TOKEN": "r"}
    km = {"clusters": [{"id": "x", "priority": "high", "queries": [f"q {i}" for i in range(50)]}]}

    def down(text):
        calls.append(1)
        raise RuntimeError("claude exit 1")
    with mock.patch.object(bw, "LOG", log), mock.patch.object(gs, "env", lambda k, d="": env.get(k, d)), \
            mock.patch.object(bw.gs, "load_json", side_effect=lambda p, d=None: km if p == bw.KEYWORDS else
                              (json.loads(Path(p).read_text()) if Path(p).exists() else d)):
        bw.run(today=dt.date(2026, 12, 2), ask=down, pub=lambda *a: 1 / 0, runs_left=1)
    assert len(calls) == 4, "two searches, two attempts each, then stop"
    assert json.loads(log.read_text()) == []


def test_topics_lost_to_an_outage_come_back():
    km = {"clusters": [{"id": "x", "priority": "high", "queries": ["a q", "b q", "c q"]}]}
    log = [{"query": "a q", "status": "rejected", "why": "answer unreadable: claude exit 1"},
           {"query": "b q", "status": "rejected", "why": "only 90 words"}]
    assert [q for q, _ in bw.topics(km, log)] == ["a q", "c q"]
