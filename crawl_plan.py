"""Which towns the daily crawl visits, in priority order (GD-37).

  python crawl_plan.py            prints a comma-separated town list for nhmeet.py crawl --towns ... --keep-order
  python crawl_plan.py --explain  prints the three parts and their sizes

1. The pilot towns in civic.json (town records pilot: fresh agendas and calendars every day).
2. The watch list: up to WATCH towns with the most nuclear, energy or data center records for meetings in the last
   120 days or coming up, so new items there reach Slack and the site within a day.
3. Every other crawlable town, longest since its last crawl first. The crawl stops at its time limit, so each day
   picks up where the last left off; with the Monday crawl that visits every town about once a week.
Towns that can't be crawled (bot challenge, no website, robots.txt) are left out.
"""
import datetime as dt, json, os, sqlite3, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WATCH = 30
SKIP = ("blocked_bot_challenge", "no_website", "robots_disallowed")


def plan(conn, today=None):
    today = today or dt.date.today()
    kw = json.load(open(os.path.join(ROOT, "keywords.json"), encoding="utf8"))["topics"]
    topics = [k for k, v in kw.items() if v.get("group") in ("energy", "data_center")]
    every = [t["name"] for t in json.load(open(os.path.join(ROOT, "towns.json"), encoding="utf8"))]
    status = dict(conn.execute("SELECT name, crawl_status FROM towns"))
    last = dict(conn.execute("SELECT name, crawled_at FROM towns"))
    ok = [t for t in every if status.get(t) not in SKIP]
    pilot = [t for t in json.load(open(os.path.join(ROOT, "civic.json"), encoding="utf8"))["towns"] if t in ok]
    lo, hi = (today - dt.timedelta(120)).isoformat(), (today + dt.timedelta(120)).isoformat()
    q = f"""SELECT d.town, count(DISTINCT d.sha256) n FROM hits h JOIN documents d ON d.id=h.doc_id
            WHERE h.topic IN ({",".join("?" * len(topics))}) AND h.score>=8 AND h.zoning_context>0
            AND d.meeting_date BETWEEN ? AND ? GROUP BY d.town ORDER BY n DESC"""
    watch = [t for t, _ in conn.execute(q, topics + [lo, hi]) if t in ok and t not in pilot][:WATCH]
    rest = sorted((t for t in ok if t not in pilot and t not in watch), key=lambda t: last.get(t) or "")
    return pilot, watch, rest


if __name__ == "__main__":
    conn = sqlite3.connect(os.path.join(ROOT, "nh_meetings.db"), timeout=60)
    pilot, watch, rest = plan(conn)
    if "--explain" in sys.argv:
        print(f"pilot {len(pilot)}: {', '.join(pilot)}\nwatch {len(watch)}: {', '.join(watch)}\nrest {len(rest)}, first: {', '.join(rest[:10])}")
    else:
        print(",".join(pilot + watch + rest))
