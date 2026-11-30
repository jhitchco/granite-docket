"""Email the alerts digest (digest.py: grouped, with Claude summaries) through SendGrid (railway/mail.py).

  python /app/railway/send_digest.py weekly|daily        run from the repo clone, after site.py

1. The full digest goes to each address in DIGEST_TO (the owner copy).
2. Weekly only: the full digest is archived (digests/<date>.json) and its page written into docs/ and the live site,
   so Slack and the site can link to it.
3. Weekly only: each confirmed subscriber (SUBSCRIBERS_DB, railway/subscribe.py) gets the digest for their groups
   and town, one message each, with an unsubscribe link and List-Unsubscribe headers.
ANTHROPIC_API_KEY turns on the summaries. DIGEST_DRY_RUN=1 prints the owner digest and counts, and sends nothing
(summaries are still written and cached). The result goes to /data/tmp/digest-result.json for notify.py.
"""
import datetime as dt, json, os, sqlite3, sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.getcwd())  # the repo clone: digest.py, summarize.py
import mail
import digest

DATA = os.environ.get("DATA_DIR", "/data")
DB = os.environ.get("SUBSCRIBERS_DB", os.path.join(DATA, "subscribers.db"))


def footer(utoken):
    link = f"{mail.SITE}/api/unsubscribe?t={utoken}"
    text = (f"\nYou get this because you signed up at {mail.SITE}/alerts/. Unsubscribe: {link}\n"
            f"To change topics or town, sign up again with new choices.\nGranite Docket, {mail.POSTAL}. Privacy: {mail.SITE}/privacy/\n")
    html = (f'<p style="margin-top:18px;color:#5b6862;font:12px/1.5 -apple-system,Segoe UI,Arial,sans-serif">You get this because you signed up at '
            f'<a href="{mail.SITE}/alerts/" style="color:#1f5c4a">granitedocket.starcube.tech</a>. <a href="{link}" style="color:#1f5c4a">Unsubscribe</a>. '
            f'To change topics or town, sign up again with new choices.<br>Granite Docket, {mail.POSTAL} · <a href="{mail.SITE}/privacy/" style="color:#1f5c4a">Privacy</a></p>')
    headers = {"List-Unsubscribe": f"<{link}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    return text, html, headers


def subscribers():
    if not os.path.exists(DB): return []
    c = sqlite3.connect(DB, timeout=30)
    return c.execute("SELECT email, groups, town, utoken FROM subscribers WHERE status='confirmed' AND groups IS NOT NULL").fetchall()


def main(period):
    dry = os.environ.get("DIGEST_DRY_RUN") == "1"
    today = dt.date.today()
    subject = f"Granite Docket {period} digest, {today:%b} {today.day}, {today:%Y}"
    out = digest.build(period)
    result = dict(period=period, count=out["count"], owner=0, subscribers=0, sent=0, failed=0, skipped_empty=0, url=None)

    owners = [a.strip() for a in os.environ.get("DIGEST_TO", "").split(",") if a.strip()]
    if dry or not mail.sender()[0] or not owners:
        if not dry: print("digest: no mail key or DIGEST_TO; printing instead of sending")
        print(f"Subject: {subject}\n\n{out['text']}")
    else:
        for a in owners:
            ok, detail = mail.send(a, subject, out["text"], out["html"])
            result["owner"] += ok
            if not ok: print(f"digest: owner copy failed: {detail}")
        print(f"digest: sent to {result['owner']} recipient(s)")

    if period == "weekly":
        result["url"] = digest.archive(out)
        live = os.path.realpath(os.path.join(DATA, "site", "current"))
        n = digest.pages([os.path.join(os.getcwd(), "docs")] + ([live] if os.path.isdir(live) else []))
        print(f"digest: archived at {result['url']} ({n} weekly digests online)")

        subs = subscribers()
        result["subscribers"] = len(subs)
        combos = defaultdict(list)
        for email, groups, town, utoken in subs:
            combos[(groups, town or "")].append((email, utoken))
        for (groups, town), people in combos.items():
            d = digest.build(period, town or None, groups.split(","), summaries=True)
            if not d["count"]:
                result["skipped_empty"] += len(people); continue
            for email, utoken in people:
                if dry: continue
                ft, fh, headers = footer(utoken)
                ok, detail = mail.send(email, subject, d["text"] + ft, d["html"] + fh, headers)
                result["sent" if ok else "failed"] += 1
                if not ok: print(f"digest: subscriber send failed: {detail}")
        print(f"digest: {len(subs)} confirmed subscriber(s), {len(combos)} distinct choice(s): sent {result['sent']}, "
              f"failed {result['failed']}, nothing new for {result['skipped_empty']}" + (" (dry run, nothing sent)" if dry else ""))

    os.makedirs(os.path.join(DATA, "tmp"), exist_ok=True)
    try: json.dump(result, open(os.path.join(DATA, "tmp", "digest-result.json"), "w"))
    except OSError: pass
    return 0 if not result["failed"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "weekly"))
