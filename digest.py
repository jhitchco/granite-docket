"""The alert digest: records from the last day or week, grouped Housing / Energy / Data centers, as text and HTML.

  python digest.py weekly|daily [--town Bow] [--groups housing,energy] [--json] [--no-summaries]

A digest covers meetings in the last day or week and the next two weeks, plus any record found in that day or week
(a notice for next month's meeting, minutes for last month's). Each item carries a Claude summary and a
for / neutral / against signal from summarize.py when ANTHROPIC_API_KEY is set; otherwise its excerpt.
railway/send_digest.py emails the --json output. `python alerts.py digest` prints the text.
"""
import argparse, datetime as dt, html, json, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SITE = "https://granitedocket.starcube.tech"
# The four alert groups. Nuclear is part of Energy; it is its own group too, for people who only want nuclear.
# Order is Jeremy's (2026-11-30): nuclear, energy, data centers, housing. Energy includes nuclear for subscriptions and
# feeds, but the email shows Nuclear as its own first section and Energy without it.
GROUPS = {
    "nuclear": ("Nuclear", ["nuclear"]),
    "energy": ("Energy", ["nuclear", "solar", "battery_storage", "wind", "transmission", "community_power", "gas", "hydro",
                          "ev_charging", "efficiency"]),
    "data_center": ("Data centers", ["data_center"]),
    "housing": ("Housing", ["housing"]),
}
SECTIONS = ["nuclear", "energy", "data_center", "housing"]  # how the email is laid out
ICON = {"for": "🟢", "neutral": "⚪", "against": "🔴", None: "•"}
DOT = {"for": "#1f9d55", "neutral": "#9aa5a0", "against": "#c0392b", None: "#5b6862"}
BOARD = {"select_board": "Select board", "town_meeting": "Town meeting", "economic_dev": "Economic development",
         "heritage_historic": "Historic district", "zoning": "Zoning board", "planning": "Planning board",
         "energy": "Energy committee", "conservation": "Conservation commission", "budget": "Budget committee",
         "school": "School board", "other": "Town"}
TYPE = {"other": "record", "notice": "notice", "warrant": "warrant"}
e = html.escape


def nice(d):
    try: d = dt.date.fromisoformat(d)
    except (TypeError, ValueError): return d or ""
    return f"{d:%b} {d.day}, {d.year}"


def select(period, town=None, groups=None, data_path=None, today=None):
    data = json.load(open(data_path or os.path.join(ROOT, "docs", "alerts", "data.json"), encoding="utf8"))
    today = today or dt.date.today()
    lo = (today - dt.timedelta(1 if period == "daily" else 7)).isoformat()
    hi = (today + dt.timedelta(14)).isoformat()
    topics = {t for g in (groups or SECTIONS) for t in GROUPS[g][1]}
    sel = [i for i in data["items"] if (lo <= i["date"] <= hi or i.get("found", "") >= lo)
           and (not town or i["town"] == town) and i["topic"] in topics]
    return sel, lo, hi, today


def sections(sel, groups=None):
    """[(group label, [(subheading or None, items)])] in email order."""
    want = set(groups or SECTIONS)
    out = []
    for g in SECTIONS:
        if g == "nuclear": on, topics = bool(want & {"nuclear", "energy"}), ["nuclear"]
        elif g == "energy": on, topics = "energy" in want, [t for t in GROUPS["energy"][1] if t != "nuclear"]
        else: on, topics = g in want, GROUPS[g][1]
        if not on: continue
        subs = []
        for t in topics:
            its = sorted((i for i in sel if i["topic"] == t), key=lambda i: (i["date"], i["town"]))
            if its: subs.append((its[0]["label"] if len(topics) > 1 else None, its))
        if subs or g == "nuclear": out.append((GROUPS[g][0], subs))  # nuclear leads, so say when there's nothing new
    return out


def when(i, today):
    w = ("upcoming meeting " if i["date"] > today.isoformat() else "meeting ") + nice(i["date"])
    return w + (f" (found {nice(i['found'])})" if i.get("found") and i["found"] != i["date"] else "")


def body(i):
    if i.get("summary"): return i["summary"]
    pre, hit, post = i["excerpt"]
    return f"…{pre[-120:]}[{hit}]{post[:120]}…"


def render(sel, lo, hi, today, period, town=None, groups=None):
    secs = sections(sel, groups)
    ai = any(i.get("summary") for i in sel)
    n = sum(len(its) for _, subs in secs for _, its in subs)
    scope = f"{town}, " if town else ""
    head = f"{scope}{n} record{'s' if n != 1 else ''}: meetings {nice(lo)} to {nice(hi)}, plus records found since {nice(lo)}."
    note = ("Summaries and signals are an AI read of each record (Claude), not the town's words. Open the link before relying on one."
            if ai else "")
    legend = "🟢 toward building or allowing it   ⚪ informational   🔴 against it" if ai else ""
    t = [f"Granite Docket {period} digest", head] + ([note, legend] if ai else []) + [""]
    h = [f'<div style="font:15px/1.45 -apple-system,Segoe UI,Arial,sans-serif;color:#18201d;max-width:680px">',
         f'<h2 style="margin:0 0 4px">Granite Docket {e(period)} digest</h2><p style="margin:0 0 6px;color:#5b6862">{e(head)}</p>']
    if ai:
        h.append(f'<p style="margin:0 0 6px;color:#5b6862;font-size:13px">{e(note)}</p>'
                 + '<p style="margin:0 0 14px;font-size:13px">' + " &nbsp; ".join(
                     f'<span style="color:{DOT[s]}">●</span> {lab}' for s, lab in
                     (("for", "toward building or allowing it"), ("neutral", "informational"), ("against", "against it"))) + "</p>")
    for label, subs in secs:
        cnt = sum(len(x) for _, x in subs)
        t += [f"{label.upper()} ({cnt})", ""]
        h.append(f'<h3 style="margin:22px 0 6px;border-bottom:2px solid #18201d;padding-bottom:3px">{e(label)} <span style="color:#5b6862;font-weight:400">({cnt})</span></h3>')
        if not subs:
            t += ["   No new records this period.", ""]
            h.append('<p style="margin:0 0 12px;color:#5b6862">No new records this period.</p>')
        for sub, its in subs:
            if sub:
                t += [f"  {sub} ({len(its)})", ""]
                h.append(f'<h4 style="margin:14px 0 4px;color:#5b6862">{e(sub)} ({len(its)})</h4>')
            for i in its:
                sig = i.get("signal") if i.get("summary") else None
                board = BOARD.get(i["board"], (i["board"] or "").replace("_", " ").capitalize())
                kind = TYPE.get(i["type"], i["type"] or "record")
                line = f"{i['town']} · {board} {kind} · {when(i, today)}" + (" · moratorium mentioned" if i.get("moratorium") else "")
                t += [f"{ICON[sig]} {line}", f"   {body(i)}", f"   {i['url']}", ""]
                h.append(f'<p style="margin:0 0 12px"><span style="color:{DOT[sig]};font-size:17px">●</span> '
                         f'<b>{e(i["town"])}</b> <span style="color:#5b6862">· {e(board)} {e(kind)} · {e(when(i, today))}'
                         f'{" · moratorium mentioned" if i.get("moratorium") else ""}</span><br>{e(body(i))}<br>'
                         f'<a href="{e(i["url"])}" style="color:#1f5c4a">{e(i["title"][:110] or "Open the record")}</a></p>')
    if not secs:
        t += ["No new records in this period.", ""]
        h.append("<p>No new records in this period.</p>")
    t.append(f"Alerts page and feeds: {SITE}/alerts/")
    h.append(f'<p style="margin-top:22px;color:#5b6862;font-size:13px"><a href="{SITE}/alerts/" style="color:#1f5c4a">Alerts page and feeds</a></p></div>')
    return dict(text="\n".join(t) + "\n", html="".join(h), count=n)


def build(period, town=None, groups=None, data_path=None, summaries=True):
    sel, lo, hi, today = select(period, town, groups, data_path)
    if summaries:
        import summarize
        n = summarize.summarize(sel, os.path.join(ROOT, "nh_meetings.db"))
        if n: print(f"digest: {n} new summaries", file=sys.stderr, flush=True)
    return render(sel, lo, hi, today, period, town, groups)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("period", choices=["daily", "weekly"]); ap.add_argument("--town"); ap.add_argument("--data")
    ap.add_argument("--groups", help="comma-separated: " + ",".join(GROUPS)); ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-summaries", action="store_true")
    a = ap.parse_args()
    out = build(a.period, a.town, a.groups.split(",") if a.groups else None, a.data, not a.no_summaries)
    print(json.dumps(out, ensure_ascii=False) if a.json else out["text"])


# ---- archive: each weekly digest (the full, every-group version) is kept in digests/<date>.json, committed by the
# weekly job, and shown at /digest/ so Slack and the site can link to it. site.py rebuilds the pages on every run.
ARCHIVE = os.path.join(ROOT, "digests")


def archive(out, day=None):
    os.makedirs(ARCHIVE, exist_ok=True)
    day = day or dt.date.today().isoformat()
    json.dump(dict(date=day, count=out["count"], html=out["html"], text=out["text"]),
              open(os.path.join(ARCHIVE, f"{day}.json"), "w", encoding="utf8"), ensure_ascii=False)
    return f"{SITE}/digest/{day}/"


def pages(out_dirs):
    """Write /digest/index.html and /digest/<date>/index.html into each site directory."""
    from layout import page
    days = sorted((f[:-5] for f in os.listdir(ARCHIVE) if f.endswith(".json")), reverse=True) if os.path.isdir(ARCHIVE) else []
    for out in out_dirs:
        for d in days:
            a = json.load(open(os.path.join(ARCHIVE, f"{d}.json"), encoding="utf8"))
            body = (f'<header class="hd"><div class="eyebrow">Weekly digest</div><h1>{e(nice(d))}</h1>'
                    f'<p class="lede">{a["count"]} records. <a href="../../alerts/index.html#signup">Get this by email</a> · <a href="../index.html">All digests</a></p></header>'
                    f'<div style="background:#fff;padding:18px 20px;border-radius:6px">{a["html"]}</div>')
            p = os.path.join(out, "digest", d, "index.html"); os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w", encoding="utf8").write(page(f"Weekly digest, {nice(d)} · Granite Docket", 2, body, f"Granite Docket weekly digest for {nice(d)}"))
        rows = "".join(f'<li><a href="{d}/index.html">{e(nice(d))}</a></li>' for d in days)
        body = ('<header class="hd"><div class="eyebrow">Weekly digest</div><h1>Weekly digests</h1>'
                '<p class="lede">Each Monday: new records on housing, energy and data centers, with a one-line summary of each. '
                '<a href="../alerts/index.html#signup">Get it by email</a>.</p></header>'
                f'<ul class="dlist">{rows or "<li>None yet. The first one comes out after the Monday crawl.</li>"}</ul>')
        p = os.path.join(out, "digest", "index.html"); os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w", encoding="utf8").write(page("Weekly digests · Granite Docket", 1, body, "Granite Docket weekly digests"))
    return len(days)
