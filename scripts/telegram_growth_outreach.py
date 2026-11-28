#!/usr/bin/env python3
"""Email outreach to Telegram channels that PUBLICLY invite advertising/promotion inquiries.

Eligible only when the registry holds public evidence (quote + https URL) that the channel accepts
promo/ad inquiries (policy kind allowed / admin_approval / paid) AND a publicly listed email. One initial
email, at most one follow-up after OUTREACH_FOLLOWUP_DAYS (default 7) without a reply, never again after a
reply, decline or opt-out. OUTREACH_DAILY_CAP (default 5) emails per day. Plain text, honest identity,
opt-out line. Replies are detected over IMAP by In-Reply-To/References against our Message-IDs.

Telegram-only contacts and web forms are never automated (bots cannot start chats; no user-account
automation; no form bots): the daily report lists one-tap links / form URLs for the owner.

Config (.env only; never printed): ENABLE_TELEGRAM_OUTREACH=1, OUTREACH_SMTP_HOST, OUTREACH_SMTP_PORT
(465 SSL or 587 STARTTLS), OUTREACH_SMTP_USER, OUTREACH_SMTP_PASS (an app password), OUTREACH_FROM_NAME,
optional OUTREACH_FROM, OUTREACH_IMAP_HOST/PORT/USER/PASS (default to the SMTP login), OUTREACH_DAILY_CAP.
Usage: python3 scripts/telegram_growth_outreach.py run [--dry-run] | check-replies
"""
import argparse
import datetime as dt
import email
import email.utils
import imaplib
import re
import smtplib
import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gs_common as gs  # noqa: E402
import telegram_growth as tg  # noqa: E402

NAME = "telegram-outreach"
STOP_STATES = {"replied", "declined", "opted_out"}
DECLINE_RE = re.compile(r"\b(no thanks|not interested|unsubscribe|stop|remove me|don'?t contact|do not contact|no)\b", re.I)


def _int(key, default):
    try:
        return int(gs.env(key, str(default)) or default)
    except ValueError:
        return default


def config():
    keys = ("OUTREACH_SMTP_HOST", "OUTREACH_SMTP_USER", "OUTREACH_SMTP_PASS", "OUTREACH_FROM_NAME")
    status, missing = gs.integration_status(*keys)
    return status, missing


def eligible(ch):
    """None if we may email this channel now (initial or follow-up decided by caller), else reason."""
    pol = ch.get("promo_policy") or {}
    if ch.get("username") in tg.own_channels():
        return "own channel"
    if ch.get("status") == "not_allowed":
        return "channel does not allow promotion"
    if pol.get("kind") not in tg.INVITES_INQUIRIES or not pol.get("quote") or not str(pol.get("url", "")).startswith("https://"):
        return "no public invitation for promo inquiries (quote + URL)"
    if not tg.EMAIL_RE.match(str((ch.get("contact") or {}).get("email", ""))):
        return "no public email"
    if (ch.get("outreach") or {}).get("state") in STOP_STATES:
        return f"outreach closed ({ch['outreach']['state']})"
    return None


def next_action(ch, at):
    o = ch.get("outreach") or {}
    state = o.get("state", "none")
    if state == "none":
        return "initial"
    if state == "contacted":
        sent = [h for h in o.get("history", []) if h.get("method") == "email" and h.get("state") == "contacted"]
        if sent and at - dt.datetime.fromisoformat(sent[-1]["at"]) >= dt.timedelta(days=_int("OUTREACH_FOLLOWUP_DAYS", 7)):
            return "followup"
    return None  # followed_up, manual telegram contact, or too early


def compose(u, ch, kind, prev_id=None):
    sender = gs.env("OUTREACH_FROM") or gs.env("OUTREACH_SMTP_USER")
    m = EmailMessage()
    m["From"] = email.utils.formataddr((gs.env("OUTREACH_FROM_NAME", "Going Social Deals"), sender))
    m["To"] = ch["contact"]["email"]
    title = ch.get("title") or f"@{u}"
    m["Subject"] = (f"Promotion inquiry: {title}" if kind == "initial" else f"Re: Promotion inquiry: {title}")
    m["Message-ID"] = email.utils.make_msgid(domain=(sender.split("@")[-1] if "@" in sender else "goingsocial.local"))
    m["Date"] = email.utils.formatdate(localtime=True)
    if prev_id:
        m["In-Reply-To"] = prev_id
        m["References"] = prev_id
    evidence = ch["promo_policy"]["url"]
    if kind == "initial":
        body = (f"Hello,\n\nI'm writing from Going Social Deals ({gs.SITE_URL}, Telegram: https://t.me/goingsocial), "
                f"a small site that lists handpicked products from Amazon India by category (home, kitchen, decor, "
                f"gadgets and devotional gifts).\n\nI saw that {title} accepts promotion inquiries ({evidence}). Could you "
                f"share your rate card or placement terms (formats, frequency, timing, how bookings work)?\n\n"
                f"Our posts are always labelled as ads / affiliate links, with no fake prices, discounts or urgency, "
                f"and we're happy to follow your format.\n\nThank you,\n{gs.env('OUTREACH_FROM_NAME', 'Going Social Deals')}\n"
                f"Going Social Deals · {gs.SITE_URL}\n\nIf you'd rather not hear from us, just reply \"no\" and we won't contact you again.")
    else:
        body = (f"Hello,\n\nA short follow-up on my note about promoting Going Social Deals ({gs.SITE_URL}) in {title}. "
                f"If you take promotions, I'd be glad to see your rate card or terms. If not, no problem at all.\n\n"
                f"Thank you,\n{gs.env('OUTREACH_FROM_NAME', 'Going Social Deals')}\n\n"
                f"This is my last message unless you reply. Reply \"no\" and we won't contact you again.")
    m.set_content(body)
    return m


def smtp_send(msg, factory=None):
    host, port = gs.env("OUTREACH_SMTP_HOST"), _int("OUTREACH_SMTP_PORT", 465)
    user, pw = gs.env("OUTREACH_SMTP_USER"), gs.env("OUTREACH_SMTP_PASS")
    if factory:
        s = factory(host, port)
    elif port == 465:
        s = smtplib.SMTP_SSL(host, port, timeout=30)
    else:
        s = smtplib.SMTP(host, port, timeout=30)
        s.starttls()
    try:
        s.login(user, pw)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


def run(dry_run=False, at=None, smtp_factory=None):
    if gs.env("ENABLE_TELEGRAM_OUTREACH") != "1" and not dry_run:
        return "outreach skipped (ENABLE_TELEGRAM_OUTREACH is off)"
    status, missing = config()
    if status != gs.CONFIGURED and not dry_run:
        return f"outreach NOT_CONFIGURED (missing {', '.join(missing)})"
    at = at or dt.datetime.now()
    with gs.FileLock("telegram-outreach"):
        reg = tg.load_registry()
        ledger = gs.load_json(tg.DIR / "outreach-ledger.json", [])
        cap = _int("OUTREACH_DAILY_CAP", 5)
        sent_today = sum(1 for e in ledger if e.get("method") == "email" and e.get("state") in ("contacted", "followed_up")
                         and str(e.get("at", ""))[:10] == str(at.date()))
        stats = tg.channel_stats(reg)
        sent, skipped = 0, 0
        for u in sorted(reg, key=lambda k: -tg.priority(reg[k], stats)):
            ch = reg[u]
            if eligible(ch):
                continue
            action = next_action(ch, at)
            if not action:
                continue
            if sent_today + sent >= cap:
                skipped += 1
                continue
            prev = next((h.get("message_id") for h in reversed(ch.get("outreach", {}).get("history", []))
                         if h.get("method") == "email" and h.get("message_id")), None)
            msg = compose(u, ch, action, prev if action == "followup" else None)
            if dry_run:
                print(f"--- DRY RUN to @{u} ({action})\n{msg}")
                sent += 1
                continue
            try:
                smtp_send(msg, smtp_factory)
                tg.mark_outreach(reg, u, "email", "contacted" if action == "initial" else "followed_up",
                                 f"{action} email sent", message_id=msg["Message-ID"], to=msg["To"])
                sent += 1
            except Exception as e:
                tg.mark_outreach(reg, u, "email", ch.get("outreach", {}).get("state", "none"),
                                 f"send failed: {type(e).__name__}: {str(e)[:120]}")
                tg.append_log("outreach-ledger.json", {"username": u, "method": "email", "state": "failed",
                                                       "note": f"{type(e).__name__}"})
        tg.save_registry(reg)
    return f"outreach: {sent} email(s) {'drafted' if dry_run else 'sent'}, {skipped} over daily cap ({cap})"


def _text_of(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain":
                return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        return ""
    return (msg.get_payload(decode=True) or b"").decode(msg.get_content_charset() or "utf-8", "replace")


def classify_reply(text):
    first = "\n".join(l for l in text.splitlines() if not l.startswith(">"))[:400]
    return "declined" if DECLINE_RE.search(first.strip()[:120]) else "replied"


def check_replies(imap_factory=None, days=21):
    status, missing = config()
    if status != gs.CONFIGURED:
        return f"reply check NOT_CONFIGURED (missing {', '.join(missing)})"
    reg = tg.load_registry()
    ids = {}
    for u, ch in reg.items():
        for h in (ch.get("outreach") or {}).get("history", []):
            if h.get("message_id"):
                ids[h["message_id"].strip()] = u
    if not ids:
        return "no outreach emails to match"
    host = gs.env("OUTREACH_IMAP_HOST") or gs.env("OUTREACH_SMTP_HOST").replace("smtp.", "imap.")
    port = _int("OUTREACH_IMAP_PORT", 993)
    user = gs.env("OUTREACH_IMAP_USER") or gs.env("OUTREACH_SMTP_USER")
    pw = gs.env("OUTREACH_IMAP_PASS") or gs.env("OUTREACH_SMTP_PASS")
    box = (imap_factory or imaplib.IMAP4_SSL)(host, port)
    found = 0
    try:
        box.login(user, pw)
        box.select("INBOX", readonly=True)
        since = (dt.date.today() - dt.timedelta(days=days)).strftime("%d-%b-%Y")
        typ, data = box.search(None, f"(SINCE {since})")
        for num in (data[0].split() if data and data[0] else []):
            typ, parts = box.fetch(num, "(RFC822)")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
            msg = email.message_from_bytes(raw)
            refs = " ".join(filter(None, [msg.get("In-Reply-To", ""), msg.get("References", "")]))
            u = next((ids[i] for i in re.findall(r"<[^>]+>", refs) if i in ids), None)
            if not u or (reg[u].get("outreach") or {}).get("state") in STOP_STATES:
                continue
            state = classify_reply(_text_of(msg))
            tg.mark_outreach(reg, u, "email", state, "reply received",
                             snippet=re.sub(r"\s+", " ", _text_of(msg))[:200], from_=msg.get("From", "")[:120])
            found += 1
    finally:
        try:
            box.logout()
        except Exception:
            pass
    tg.save_registry(reg)
    return f"replies matched: {found}"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "check-replies"])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(run(a.dry_run) if a.cmd == "run" else check_replies())
    return 0


if __name__ == "__main__":
    sys.exit(main())
