"""Project SEO skills (.claude/skills/seo-*): SKILL.md frontmatter + the read-only helper scripts
(site audit, internal-link graph, JSON-LD validator) on small fixture sites. No network."""
import importlib.util
import json
import re
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / ".claude" / "skills"
EXPECTED = {"seo-site-audit", "seo-search-console", "seo-keyword-research", "seo-affiliate-commerce",
            "seo-content-brief", "seo-internal-linking", "seo-content-refresh", "seo-schema-validator",
            "seo-competitor-analysis", "seo-conversion-analysis", "seo-organic-growth-plan"}


def load(rel):
    spec = importlib.util.spec_from_file_location(Path(rel).stem, SKILLS / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


site_audit = load("seo-site-audit/scripts/site_audit.py")
link_graph = load("seo-internal-linking/scripts/link_graph.py")
schema = load("seo-schema-validator/scripts/validate_schema.py")

BASE = "https://goingsocial-deals.netlify.app"


def page(title, desc, canonical, body, extra_head="", robots=""):
    return (f"<!doctype html><html><head><title>{title}</title><meta name=\"description\" content=\"{desc}\">"
            f"{f'<link rel=canonical href={canonical}>' if canonical else ''}"
            f"{f'<meta name=robots content={robots}>' if robots else ''}"
            f"<meta property=og:title content=x><meta property=og:description content=x><meta property=og:image content=x>"
            f"{extra_head}</head><body>{body}</body></html>")


class TestSkillFiles(unittest.TestCase):
    def test_all_eleven_skills_have_valid_frontmatter(self):
        found = {}
        for f in SKILLS.glob("seo-*/SKILL.md"):
            text = f.read_text()
            m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
            self.assertIsNotNone(m, f"{f} has no YAML frontmatter")
            fm = dict(re.findall(r"^(name|description):\s*(.+)$", m.group(1), re.M))
            self.assertEqual(fm.get("name"), f.parent.name, f)
            self.assertGreater(len(fm.get("description", "")), 80, f"{f}: description too vague")
            self.assertLess(len(fm["description"]), 1024, f"{f}: description too long")
            self.assertIn("Going Social", text, f"{f}: not project-specific")
            found[fm["name"]] = f
        self.assertEqual(set(found), EXPECTED)

    def test_skills_carry_the_guardrails(self):
        for name in EXPECTED:
            text = (SKILLS / name / "SKILL.md").read_text().lower()
            self.assertIn("never invent", text, name)
            self.assertRegex(text, r"guardrails", name)


class Site(unittest.TestCase):
    def setUp(self):
        self.site = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.site, ignore_errors=True)

    def write(self, rel, text):
        f = self.site / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)


class TestSiteAudit(Site):
    def test_detects_core_problems(self):
        words = " word" * 300
        self.write("index.html", page("Home", "d" * 100, f"{BASE}/",
                                      f"<h1>H</h1><a href='/a.html'>A</a>{words} As an Amazon Associate we earn."))
        self.write("a.html", page("Home", "short", None,
                                  "<h1>A</h1><h1>B</h1><img src=x.png><a href='https://www.amazon.in/dp/B0X?tag=t'>buy</a>"))
        self.write("hidden.html", page("Hidden page title", "d" * 100, f"{BASE}/hidden.html", "<h1>x</h1>", robots="noindex"))
        self.write("sitemap.xml", f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{BASE}/</loc></url>'
                                  f'<url><loc>{BASE}/hidden.html</loc></url><url><loc>{BASE}/gone.html</loc></url></urlset>')
        self.write("robots.txt", "User-agent: *\nAllow: /\n")
        res = site_audit.audit(self.site, BASE)
        checks = {(f["check"], f["page"]) for f in res["findings"]}
        details = " ".join(f["detail"] for f in res["findings"])
        for c in [("canonical", "a.html"), ("h1", "a.html"), ("img-alt", "a.html"), ("rel-sponsored", "a.html"),
                  ("disclosure", "a.html"), ("thin-content", "a.html"), ("robots", "robots.txt")]:
            self.assertIn(c, checks)
        self.assertTrue(any(f["check"] == "duplicate-title" for f in res["findings"]))
        self.assertIn("noindex page listed", details)
        self.assertIn("URL has no file", details)
        self.assertIn("indexable page not in sitemap", details)
        self.assertNotIn(("thin-content", "index.html"), checks)

    def test_clean_page_passes(self):
        words = " word" * 300
        self.write("index.html", page("Going Social Deals home", "d" * 100, f"{BASE}/", f"<h1>H</h1>{words}"))
        self.write("sitemap.xml", f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{BASE}/</loc></url></urlset>')
        self.write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
        res = site_audit.audit(self.site, BASE)
        self.assertEqual(res["summary"]["error"], 0, res["findings"])


class TestLinkGraph(Site):
    def test_orphans_depth_broken_and_pretty_urls(self):
        self.write("index.html", "<a href='/picks'>All picks</a><a href='guides/'>Guides</a><a href='/missing.html'>x</a>"
                                 "<a href='https://www.amazon.in/dp/B0X'>ext</a><a href='#top'>top</a>")
        self.write("picks.html", "<a href='/'>Home</a><a href='deep1.html'>d1</a>")
        self.write("guides/index.html", "<a href='../picks.html'>Picks</a>")
        self.write("deep1.html", "<a href='deep2.html'>d2</a>")
        self.write("deep2.html", "<a href='deep3.html'>d3</a>")
        self.write("deep3.html", "<a href='deep4.html'>d4</a>")
        self.write("deep4.html", "end")
        self.write("orphan.html", "<a href='/'>Home</a>")
        self.write("private.html", "<meta name=robots content='noindex'>")
        res = link_graph.graph(self.site)
        self.assertEqual(res["orphans"], ["orphan.html"])  # noindex private.html is not an orphan problem
        self.assertEqual([b["href"] for b in res["broken_internal_links"]], ["/missing.html"])
        depth = {r["page"]: r["depth"] for r in res["pages"]}
        self.assertEqual(depth["picks.html"], 1)
        self.assertEqual(depth["guides/index.html"], 1)
        self.assertIn("deep4.html", res["deep_pages"])
        anchors = {r["page"]: r["top_anchors"] for r in res["pages"]}
        self.assertIn(("All picks", 1), anchors["picks.html"])

    def test_redirect_rules_are_not_broken_links(self):
        self.write("_redirects", "# deals\n/go/deal-1 https://store.example/x 302!\n/old/* /new/:splat 301\n")
        self.write("index.html", "<a href='/go/deal-1'>deal</a><a href='/go/deal-2'>gone</a>")
        res = link_graph.graph(self.site)
        self.assertEqual([b["href"] for b in res["broken_internal_links"]], ["/go/deal-2"])

    def test_image_sitemap_entries_are_not_pages(self):
        self.write("index.html", page("Home", "d" * 100, f"{BASE}/", "<h1>H</h1>"))
        self.write("sitemap.xml", '<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                   'xmlns:image="http://www.google.com/schemas/sitemap-image/1.1"><url><loc>' + BASE + '/</loc>'
                   '<image:image><image:loc>' + BASE + '/assets/a.jpg</image:loc></image:image></url></urlset>')
        (self.site / "assets").mkdir()
        (self.site / "assets" / "a.jpg").write_bytes(b"x")
        res = site_audit.audit(self.site, BASE)
        self.assertFalse([f for f in res["findings"] if f["check"] == "sitemap" and f["severity"] == "error"])


class TestSchemaValidator(Site):
    def ld(self, obj, body="<h1>Brass Diya</h1> What size? It is small."):
        return f"<html><head><script type='application/ld+json'>{json.dumps(obj)}</script></head><body>{body}</body></html>"

    def test_forbidden_affiliate_claims_are_errors(self):
        self.write("p.html", self.ld({"@context": "https://schema.org", "@type": "Product", "name": "Brass Diya", "image": "x",
                                      "offers": {"@type": "Offer", "price": "499"}, "aggregateRating": {"ratingValue": 4.5}}))
        res = schema.validate(self.site)
        msgs = " ".join(f["detail"] for f in res["findings"] if f["severity"] == "error")
        self.assertIn("offers", msgs)
        self.assertIn("aggregateRating", msgs)

    def test_breadcrumb_faq_article_and_parse_errors(self):
        self.write("ok.html", self.ld({"@graph": [
            {"@type": "BreadcrumbList", "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": "https://goingsocial-deals.netlify.app/"},
                {"@type": "ListItem", "position": 2, "name": "Diya"}]},
            {"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "What size?"}]},
            {"@type": "Article", "headline": "Diyas", "publisher": {"name": "GSD"}, "dateModified": "2026-11-29"},
            {"@type": "Product", "name": "Brass Diya", "image": "x"}]}))
        self.assertEqual(schema.validate(self.site)["summary"]["error"], 0)
        self.write("bad.html", self.ld({"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 2, "name": "Home", "item": "/relative"}]})
                   + self.ld({"@type": "FAQPage", "mainEntity": [{"@type": "Question", "name": "Hidden question?"}]})
                   .replace("<html>", "") + "<script type='application/ld+json'>{broken</script>")
        msgs = " ".join(f["detail"] for f in schema.validate(self.site)["findings"] if f["page"] == "bad.html")
        for s in ("position 2 at index 1", "not absolute https", "not visible", "does not parse"):
            self.assertIn(s, msgs)


if __name__ == "__main__":
    unittest.main()
