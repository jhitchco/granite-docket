"""Slack notices for #granitedocket (StarCube workspace) through an incoming webhook (SLACK_WEBHOOK_URL).

  python /app/railway/notify.py job daily|weekly done|failed <log file>    one system notice per job (capped)
  python /app/railway/notify.py nuclear                                    new nuclear records, one message per run

Run from the repo clone by railway/run_job.sh. System notices stop at SLACK_DAILY_MAX a day (default 3, UTC days);
nuclear records always post, batched into one message per run, each with its Claude summary and signal. The weekly
job's notice links that week's digest page. Without SLACK_WEBHOOK_URL it prints instead. Never raises: a Slack
problem must not fail a crawl.
"""
import datetime as dt, json, os, re, sqlite3, sys

import requests

sys.path.insert(0, os.getcwd())
DATA = os.environ.get("DATA_DIR", "/data")
STATE = os.path.join(DATA, "slack_state.json")
SITE = "https://granitedocket.starcube.tech"
ICON = {"for": "🟢", "neutral": "⚪", "against": "🔴"}
MAX = int(os.environ.get("SLACK_DAILY_MAX", "3"))


def state():
    try: return json.load(open(STATE))
    except (OSError, ValueError): return {}


def save(s):
    try: json.dump(s, open(STATE, "w"))
    except OSError as e: print(f"notify: could not save state: {e}")


def post(text, system=True):
    s, today = state(), dt.datetime.now(dt.timezone.utc).date().isoformat()
    if system:
        n = s.get("sys", {}).get(today, 0)
        if n >= MAX:
            print(f"notify: daily cap of {MAX} system notices reached; not posted:\n{text}"); return False
        s["sys"] = {today: n + 1}
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url:
        print(f"notify: SLACK_WEBHOOK_URL not set; would post:\n{text}"); return False
    try:
        r = requests.post(url, json={"text": text, "unfurl_links": False, "unfurl_media": False}, timeout=20)
        ok = r.status_code == 200
        if not ok: print(f"notify: Slack returned {r.status_code}: {r.text[:200]}")
    except requests.RequestException as e:
        print(f"notify: {type(e).__name__}"); ok = False
    if ok and system: save({**state(), "sys": s["sys"]})
    return ok


def esc(t): return str(t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def job(kind, status, log):
    text = open(log, encoding="utf8", errors="replace").read() if log and os.path.exists(log) else ""
    done = re.findall(r" done pages=\d+ docs=(\d+)", text)
    skipped = len(re.findall(r"skipped \(time limit\)", text))
    t0 = re.search(r"== (\d\d:\d\d):\d\d \w+ job starts", text)
    t1 = re.findall(r"== (\d\d:\d\d):\d\d ", text)
    span = f"{t0.group(1)} to {t1[-1]} UTC" if t0 and t1 else ""
    if status != "done":
        last = [l for l in text.splitlines() if l.startswith("== ")][-1:] or ["(no steps logged)"]
        err = (re.findall(r"^\w*Error.*$", text, re.M) or ["see the log"])[-1][:200]
        return post(f":warning: *{kind.capitalize()} crawl failed* ({span}). Last step: `{esc(last[0][3:])}`. {esc(err)}\n"
                    f"The live site is unchanged. Log on Railway: `{os.path.basename(log or '')}`")
    lines = [f":white_check_mark: *{kind.capitalize()} crawl done* ({span}): {len(done)} towns, {sum(map(int, done)):,} new documents"
             + (f", {skipped} towns left for the next run" if skipped else "") + f". <{SITE}/|Site> updated."]
    try:  # matches first found in this run, by group
        import digest
        items = json.load(open(os.path.join("docs", "alerts", "data.json"), encoding="utf8"))["items"]
        today = dt.date.today().isoformat()
        new = [i for i in items if i.get("found") == today]
        by = {lab: sum(1 for i in new if i["topic"] in ts and (g != "energy" or i["topic"] != "nuclear"))
              for g, (lab, ts) in digest.GROUPS.items()}  # nuclear, energy (without nuclear), data centers, housing
        if new: lines.append("New matches: " + ", ".join(f"{k} {v}" for k, v in by.items() if v) + ".")
    except Exception as e:
        print(f"notify: no match counts ({type(e).__name__})")
    if kind == "weekly":
        try:
            r = json.load(open(os.path.join(DATA, "tmp", "digest-result.json")))
            if r.get("url"):
                lines.append(f":newspaper: <{r['url']}|Weekly digest>: {r['count']} records. Emailed to {r['sent']} subscriber(s)"
                             + (f", {r['failed']} failed" if r.get("failed") else "") + ".")
        except (OSError, ValueError):
            lines.append("Weekly digest: not generated this run.")
    try:  # weekly coverage: every crawlable town should have been visited in the last 7 days
        c = sqlite3.connect("nh_meetings.db", timeout=30)
        cut = (dt.datetime.now() - dt.timedelta(days=7)).isoformat(timespec="seconds")
        stale, total = c.execute("""SELECT sum(crawled_at IS NULL OR crawled_at < ?), count(*) FROM towns
                                    WHERE crawl_status NOT IN ('blocked_bot_challenge','no_website','robots_disallowed')""", (cut,)).fetchone()
        lines.append(f"Coverage: {total - (stale or 0)} of {total} crawlable towns visited in the last 7 days"
                     + (f"; {stale} waiting." if stale else ". All covered."))
    except sqlite3.Error:
        pass
    try:
        db = os.environ.get("SUBSCRIBERS_DB", os.path.join(DATA, "subscribers.db"))
        if os.path.exists(db):
            c = sqlite3.connect(db)
            n, p = c.execute("SELECT sum(status='confirmed'), sum(status='pending') FROM subscribers").fetchone()
            lines.append(f"Subscribers: {n or 0} confirmed, {p or 0} waiting to confirm.")
    except sqlite3.Error:
        pass
    return post("\n".join(lines))


def nuclear():
    try:
        items = json.load(open(os.path.join("docs", "alerts", "data.json"), encoding="utf8"))["items"]
    except (OSError, ValueError) as e:
        print(f"notify: no alert data ({type(e).__name__})"); return False
    s = state(); seen = set(s.get("nuclear_seen", []))
    recent = (dt.date.today() - dt.timedelta(3)).isoformat()  # only recent finds, so a first run doesn't post a backlog
    new = [i for i in items if i["topic"] == "nuclear" and i["id"] not in seen and i.get("found", "") >= recent]
    s["nuclear_seen"] = sorted(seen | {i["id"] for i in items if i["topic"] == "nuclear"})[-2000:]
    if not new: save(s); print("notify: no new nuclear records"); return True
    try:
        import summarize
        summarize.summarize(new, "nh_meetings.db")
    except Exception as e:
        print(f"notify: no summaries ({type(e).__name__})")
    lines = [f":atom_symbol: *New nuclear record{'s' if len(new) != 1 else ''}* ({len(new)})"]
    for i in sorted(new, key=lambda i: i["date"])[:10]:
        board = (i.get("board") or "").replace("_", " ")
        what = i.get("summary") or f"…{i['excerpt'][0][-100:]}*{i['excerpt'][1]}*{i['excerpt'][2][:100]}…"
        lines.append(f"{ICON.get(i.get('signal'), '•')} *{esc(i['town'])}* · {esc(board)} {esc(i['type'])} · meeting {i['date']}\n"
                     f"{esc(what)} <{i['url']}|Record>")
    if len(new) > 10: lines.append(f"…and {len(new) - 10} more on the <{SITE}/topics/nuclear/index.html|nuclear page>.")
    lines.append("_Summaries and signals are an AI read of each record, not the town's words._")
    ok = post("\n".join(lines), system=False)
    if not ok:  # try these again next run (still bounded by the 3-day window)
        s["nuclear_seen"] = [x for x in s["nuclear_seen"] if x not in {i["id"] for i in new}]
    save({**state(), "nuclear_seen": s["nuclear_seen"]})
    return ok


if __name__ == "__main__":
    try:
        if sys.argv[1] == "job": job(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None)
        elif sys.argv[1] == "nuclear": nuclear()
    except Exception as e:  # never fail the crawl over a notice
        print(f"notify: {type(e).__name__}: {e}")
