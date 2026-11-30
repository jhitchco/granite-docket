"""Alerts: Atom feeds and digests for a town, a topic, or a town and topic.

Topics are the site topics in keywords.json (nuclear, data centers) plus the alert-only topics in
alerts_keywords.json (solar, battery storage, wind, transmission, housing). Alert hits are computed here over a
recent window and never written to the hits table or hits.csv, so the site's topic pages and Mettison's feed are
unchanged.

  docs/alerts/index.html                 sign-up page (feed links per topic, town, town + topic)
  docs/alerts/feeds/topic-<topic>.xml    statewide, one topic
  docs/alerts/feeds/energy-siting.xml    statewide, every energy and siting topic
  docs/alerts/feeds/town-<town>.xml      one town, every topic
  docs/alerts/feeds/<town>--<topic>.xml  one town, one topic
  docs/alerts/feeds/g-<groups>.xml       statewide, any mix of the four alert groups (digest.GROUPS: housing, energy,
  docs/alerts/feeds/<town>--g-<groups>.xml   nuclear, data centers), which the sign-up page builds from checkboxes
  docs/alerts/data.json                  every alert item in the window (for digests and email delivery)

  python alerts.py digest --period weekly [--town Bow] [--topic energy]   # text digest (see digest.py)

Feeds are deterministic: entry ids and dates come from the documents, never from the build time. An entry's <updated>
is the day the crawler found the record (never in the future); its title carries the meeting date.
Called from site.py.
"""
import argparse, datetime as dt, hashlib, json, os, re, sqlite3
from collections import defaultdict
from report import compile_cfg, snippets, CTX, NEAR
import dates

ROOT = os.path.dirname(os.path.abspath(__file__))
BASE = "https://granitedocket.starcube.tech"
PAST, AHEAD = 60, 60       # meeting dates the alerts cover
MIN_SCORE = 8              # same bar as the site's topic pages
MAX_ENTRIES = 100
ENERGY = ["nuclear", "data_center", "solar", "battery_storage", "wind", "transmission"]
TOWN_TOPIC_FEEDS = ("nuclear", "data_center", "solar", "battery_storage", "wind", "transmission", "housing")
MORATORIUM = re.compile(r"\bmoratori(um|a)\b", re.I)


def load_topics():
    base = json.load(open(os.path.join(ROOT, "keywords.json"), encoding="utf8"))
    extra = json.load(open(os.path.join(ROOT, "alerts_keywords.json"), encoding="utf8"))
    cfg = {"topics": {**base["topics"], **extra["topics"]}}
    return compile_cfg(cfg, None), base["zoning_context"]


def score_doc(text, tp, zrx):
    """The report.py scoring rule, for one document and topic. Returns (score, zoning_terms, excerpt) or None."""
    body = tp["exclude"].sub(" ", text) if tp["exclude"] else text
    strong = list(tp["strong"].finditer(body))
    if not strong: return None
    weak = list(tp["weak"].finditer(body)) if tp["weak"] else []
    terms = {m.group(0).lower() for m in strong}
    near = [m for m in strong if zrx.search(body[max(0, m.start() - NEAR):m.end() + NEAR])]
    z = len({w.group(0).lower() for m in near for w in zrx.finditer(body[max(0, m.start() - NEAR):m.end() + NEAR])})
    score = round(min(len(strong), 20) + 3 * len(terms) + 0.5 * min(len(weak), 10) + 2 * z + min(len(near), 10), 1)
    first = near[0].start() if near else 0
    sn = snippets(body[max(0, first - CTX):], tp["strong"], 1) or snippets(body, tp["strong"], 1)
    mor = any(MORATORIUM.search(body[max(0, m.start() - NEAR):m.end() + NEAR]) for m in near)
    return score, z, sn[0] if sn else None, sorted(terms), mor


def items(conn, today, clean_title):
    topics, zctx = load_topics()
    zrx = re.compile("|".join(f"(?:{w})" for w in zctx), re.I)
    lo, hi = (today - dt.timedelta(PAST)).isoformat(), (today + dt.timedelta(AHEAD)).isoformat()
    out, seen = [], set()
    for doc_id, town, board, typ, date, title, url, sha, fetched, text in conn.execute("""SELECT d.id,d.town,d.board,d.doc_type,d.meeting_date,
            d.title,d.url,d.sha256,d.fetched_at,x.text FROM documents d JOIN doc_text x ON x.id=d.id WHERE d.meeting_date BETWEEN ? AND ?
            AND d.error IS NULL AND length(x.text)>200 ORDER BY length(d.url), d.id""", (lo, hi)):
        if not dates.meeting(date, typ, today): continue
        key = hashlib.sha1(re.sub(r"\W+", "", text[:3000]).lower().encode()).hexdigest()
        for t, tp in topics.items():
            if (sha, t) in seen or (key, t) in seen: continue
            r = score_doc(text, tp, zrx)
            if not r or r[0] < MIN_SCORE or r[1] == 0 or not r[2]: continue
            sn = r[2]
            ek = (town, t, re.sub(r"\W+", "", (sn["hit"] + sn["post"][:120]).lower()))
            if ek in seen: continue  # same passage in an agenda and its packet, or two postings of one notice
            seen.update({(sha, t), (key, t), ek})
            out.append(dict(id=f"{doc_id}-{t}", topic=t, label=tp["label"], town=town, board=board, type=typ, date=date,
                            found=(fetched or date)[:10], title=clean_title(title)[:140], url=url, score=r[0], terms=r[3], moratorium=r[4],
                            excerpt=(sn["pre"][-200:], sn["hit"], sn["post"][:200])))
    out.sort(key=lambda x: (x["date"], x["id"]), reverse=True)
    return out, {k: v["label"] for k, v in topics.items()}


def x(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def atom(fid, title, subtitle, link, entries, BOARD):
    entries = entries[:MAX_ENTRIES]
    updated = max((it["found"] for it in entries), default="2024-01-01") + "T12:00:00Z"
    parts = ['<?xml version="1.0" encoding="utf-8"?>', '<feed xmlns="http://www.w3.org/2005/Atom">',
             f"<id>tag:granite-docket,2026:{x(fid)}</id>", f"<title>{x(title)}</title>", f"<subtitle>{x(subtitle)}</subtitle>",
             f'<link rel="alternate" href="{x(link)}"/>', f'<link rel="self" href="{x(BASE + "/alerts/feeds/" + fid + ".xml")}"/>',
             f"<updated>{updated}</updated>", "<author><name>Granite Docket</name></author>"]
    for it in entries:
        pre, hit, post = it["excerpt"]
        flag = "Moratorium mentioned. " if it["moratorium"] else ""
        summary = f"{flag}...{pre}[{hit}]{post}..."
        parts += ["<entry>", f"<id>tag:granite-docket,2026:{x(it['id'])}</id>",
                  f"<title>{x(it['town'])} {x(BOARD.get(it['board'], it['board']))}: {x(it['label'])} (meeting {x(it['date'])})</title>",
                  f'<link href="{x(it["url"])}"/>', f"<updated>{it['found']}T12:00:00Z</updated>",
                  f'<category term="{x(it["topic"])}" label="{x(it["label"])}"/>',
                  f"<summary>{x(summary)}</summary>", "</entry>"]
    parts.append("</feed>")
    return "\n".join(parts) + "\n"


def build(conn, page, write, slug, e, BOARD, clean_title, towns):
    today = dt.date.today()
    its, labels = items(conn, today, clean_title)
    by_topic, by_town, by_tt = defaultdict(list), defaultdict(list), defaultdict(list)
    for it in its:
        by_topic[it["topic"]].append(it); by_town[it["town"]].append(it); by_tt[(it["town"], it["topic"])].append(it)
    for t, lab in labels.items():
        write(f"alerts/feeds/topic-{slug(t)}.xml", atom(f"topic-{slug(t)}", f"{lab}: New Hampshire town meetings",
              f"Town meeting records that mention {lab.lower()} with land-use context.", f"{BASE}/alerts/", by_topic.get(t, []), BOARD))
    energy = [it for it in its if it["topic"] in ENERGY]
    write("alerts/feeds/energy-siting.xml", atom("energy-siting", "Energy siting: New Hampshire town meetings",
          "Every town record on nuclear, data centers, solar, battery storage, wind and transmission with land-use context.",
          f"{BASE}/alerts/", energy, BOARD))
    combos = defaultdict(list)
    for town in towns:
        s = slug(town)
        write(f"alerts/feeds/town-{s}.xml", atom(f"town-{s}", f"{town} NH: tracked topics", f"Town meeting records in {town} on the tracked topics.",
              f"{BASE}/civic/calendars/", by_town.get(town, []), BOARD))
    # every town and topic pair gets a feed, empty or not, so people can subscribe before the first match. Topics added
    # with the Energy page (GD-35) get per-town feeds only through the group feeds below, to keep the file count down.
    for town in towns:
        for t in [t for t in labels if t in TOWN_TOPIC_FEEDS]:
            lst = by_tt.get((town, t), [])
            write(f"alerts/feeds/{slug(town)}--{slug(t)}.xml", atom(f"{slug(town)}--{slug(t)}", f"{town} NH: {labels[t]}",
                  f"Town meeting records in {town} on {labels[t].lower()}.", f"{BASE}/alerts/", lst, BOARD))
            if lst: combos[town].append(t)
        write(f"alerts/feeds/{slug(town)}--energy-siting.xml", atom(f"{slug(town)}--energy-siting", f"{town} NH: energy siting",
              f"Town meeting records in {town} on energy and siting topics.", f"{BASE}/alerts/",
              [i for i in by_town.get(town, []) if i["topic"] in ENERGY], BOARD))
    # the four alert groups as checkboxes: one feed per distinct mix, statewide and per town. Energy includes nuclear,
    # so a mix with energy never also names nuclear: 2 (housing) x 3 (no energy, nuclear only, energy) x 2 (data
    # centers) - 1 empty = 11 mixes.
    from digest import GROUPS
    mixes = [k for k in ([h, en, d] for h in ("", "housing") for en in ("", "nuclear", "energy") for d in ("", "data_center"))]
    mixes = [sorted(x for x in m if x) for m in mixes if any(m)]
    gtopics = lambda m: {t for k in m for t in GROUPS[k][1]}
    glabel = lambda m: ", ".join(GROUPS[k][0] for k in GROUPS if k in m)
    gid = lambda m: "g-" + "-".join(slug(k) for k in m)
    gcombos = defaultdict(list)
    for m in mixes:
        ts = gtopics(m)
        write(f"alerts/feeds/{gid(m)}.xml", atom(gid(m), f"{glabel(m)}: New Hampshire town meetings",
              f"Town meeting records on {glabel(m).lower()}.", f"{BASE}/alerts/", [i for i in its if i["topic"] in ts], BOARD))
        for town in towns:
            lst = [i for i in by_town.get(town, []) if i["topic"] in ts]
            write(f"alerts/feeds/{slug(town)}--{gid(m)}.xml", atom(f"{slug(town)}--{gid(m)}", f"{town} NH: {glabel(m)}",
                  f"Town meeting records in {town} on {glabel(m).lower()}.", f"{BASE}/alerts/", lst, BOARD))
    for town in towns:
        gcombos[town] = sorted(k for k in GROUPS if any(i["topic"] in GROUPS[k][1] for i in by_town.get(town, [])))
    write("alerts/data.json", json.dumps({"from": (today - dt.timedelta(PAST)).isoformat(), "labels": labels, "items": its},
                                         ensure_ascii=False, separators=(",", ":")))

    def feed_links(fid):
        url = f"{BASE}/alerts/feeds/{fid}.xml"
        return f'<a href="feeds/{fid}.xml">Feed</a> · <a class="copy" data-url="{e(url)}" href="#">Copy link</a>'
    trows = "".join(f'<tr><td>{e(labels[t])}</td><td class="n">{len(by_topic.get(t, []))}</td><td class="n">{len({i["town"] for i in by_topic.get(t, [])})}</td><td>{feed_links("topic-" + slug(t))}</td></tr>'
                    for t in sorted(labels, key=lambda k: -len(by_topic.get(k, []))))
    recent = "".join([f"""<article class="ev"><div class="top"><span class="date">Meeting {e(i["date"])}</span><span class="chip">{e(i["label"])}</span>{'<span class="tag draft">Moratorium</span>' if i["moratorium"] else ""}</div>
<div class="meta">{e(i["town"])} · {e(BOARD.get(i["board"], i["board"]))} · {e(i["type"])}</div>
<p class="snip">…{e(i["excerpt"][0])}<mark>{e(i["excerpt"][1])}</mark>{e(i["excerpt"][2])}…</p><a class="doc" href="{e(i["url"])}" target="_blank" rel="noopener">Source: {e(i["title"])}</a></article>"""
                     for i in its if i["date"] <= today.isoformat()][:20])
    picker = json.dumps({"towns": sorted(towns), "labels": labels, "combos": {t: sorted(v) for t, v in combos.items()},
                         "groups": {k: v[0] for k, v in GROUPS.items()}, "gcombos": {t: v for t, v in gcombos.items() if v},
                         "slugs": {t: slug(t) for t in list(towns) + list(labels)}})
    body = f"""<header class="hd"><div class="eyebrow">Alerts</div><h1>Get alerts for a town and a topic</h1>
<p class="lede">Follow what New Hampshire boards say about energy projects, data centers and housing. Pick a town (or every town), tick the topics you want, and add the feed to a feed reader. New matches show up as towns post agendas and minutes.</p>
<p class="note">Get the weekly email below, or follow a feed in any feed reader. A match means a record names the topic near land-use words like ordinance, application or moratorium. Covers meetings {PAST} days back and {AHEAD} days ahead.</p></header>
<section class="calbox signup" id="signup"><h2>Get the weekly email</h2>
<p class="note">Every Monday: new records on the topics you pick, each with a one-line summary. <a href="../digest/index.html">See past digests</a>.</p>
<form method="post" action="/api/subscribe">
<label class="em">Email <input type="email" name="email" required maxlength="254" autocomplete="email" placeholder="you@example.com"></label>
<fieldset class="groups"><legend>Topics</legend>
<label><input type="checkbox" name="groups" value="nuclear" checked> Nuclear</label>
<label><input type="checkbox" name="groups" value="energy" checked> Energy <small>(solar, storage, wind, transmission, community power and more; includes nuclear)</small></label>
<label><input type="checkbox" name="groups" value="data_center" checked> Data centers</label>
<label><input type="checkbox" name="groups" value="housing" checked> Housing</label></fieldset>
<label>Town <select name="town"><option value="">Every town</option>{"".join(f'<option>{e(t)}</option>' for t in sorted(towns))}</select></label>
<label class="hp" aria-hidden="true">Leave this empty <input type="text" name="website" tabindex="-1" autocomplete="off"></label>
<button type="submit">Sign up</button>
<p class="note">We'll email you a link to confirm; nothing is sent until you do. We keep only your address and choices, never sell them or share them outside StarCube, and every email has a one-click unsubscribe. <a href="../privacy/index.html">Privacy</a>.</p>
</form></section>
<section class="calbox"><h2>Or follow a feed</h2>
<div class="pick"><label>Town <select id="at"><option value="">Every town</option></select></label>
</div>
<fieldset class="groups" id="ag"><legend>Topics</legend>
<label><input type="checkbox" value="nuclear" checked> Nuclear <small>(part of Energy; tick only this for nuclear alone)</small></label>
<label><input type="checkbox" value="energy" checked> Energy <small>(solar, storage, wind, transmission, community power, gas, hydro, nuclear, EV charging, efficiency)</small></label>
<label><input type="checkbox" value="data_center" checked> Data centers</label>
<label><input type="checkbox" value="housing" checked> Housing</label></fieldset>
<p id="aout" class="note"></p></section>
<section><h2>Statewide topics</h2><div class="tablebox"><table><thead><tr><th>Topic</th><th>Records</th><th>Towns</th><th>Subscribe</th></tr></thead>
<tbody><tr><td><b>Energy siting</b> (nuclear, data centers, solar, storage, wind, transmission)</td><td class="n">{len(energy)}</td><td class="n">{len({i["town"] for i in energy})}</td><td>{feed_links("energy-siting")}</td></tr>{trows}</tbody></table></div></section>
<section><h2>Latest matches</h2><div class="ares">{recent or '<p class="empty">No matches in the window.</p>'}</div></section>
<script>window.ALERTS={picker};</script><script src="../assets/alerts.js?v={today:%Y%m%d}"></script>"""
    write("alerts/index.html", page("Alerts · Granite Docket", 1, body, "Alerts for New Hampshire town meetings by town and topic"))
    signup_pages(page, write, e)
    return its


def digest(period, town=None, topic=None, data_path=None):
    """Plain-text digest (digest.py does the work; topic here is a group: housing, energy, nuclear, data_center)."""
    import digest as d
    return d.build(period, town, [topic] if topic else None, data_path, summaries=False)["text"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["digest"])
    ap.add_argument("--period", choices=["daily", "weekly"], default="weekly"); ap.add_argument("--town"); ap.add_argument("--topic")
    ap.add_argument("--data")
    a = ap.parse_args()
    print(digest(a.period, a.town, a.topic, a.data))


# ---- pages the sign-up service (railway/subscribe.py) sends people to, and the privacy page
OOPS = {"email": "That email address doesn't look right.", "groups": "Pick at least one topic.", "town": "Pick a town from the list.",
        "busy": "Too many sign-ups at once. Please try again in an hour.", "mail": "We couldn't send the confirmation email. Please try again later.",
        "link": "That link has expired or was already used."}


def signup_pages(page, write, e):
    back = '<p><a href="../index.html#signup">Back to alerts</a></p>'
    simple = {
        "thanks": ("Check your email", "We sent you a link to confirm your weekly email. It can take a minute; check spam if it doesn't arrive. Nothing is sent until you confirm."),
        "confirmed": ("You're signed up", "You'll get the Granite Docket weekly email on Mondays. Every email has a one-click unsubscribe link. To change topics or town, sign up again with new choices."),
        "unsubscribed": ("You're unsubscribed", "You won't get any more Granite Docket emails. You can sign up again any time."),
    }
    for slug_, (h, p) in simple.items():
        write(f"alerts/{slug_}/index.html", page(f"{h} · Granite Docket", 2, f'<header class="hd"><div class="eyebrow">Weekly email</div><h1>{e(h)}</h1><p class="lede">{e(p)}</p>{back}</header>'))
    msgs = json.dumps(OOPS)
    write("alerts/oops/index.html", page("Something went wrong · Granite Docket", 2,
          f'<header class="hd"><div class="eyebrow">Weekly email</div><h1>Something went wrong</h1><p class="lede" id="why">Please try again.</p>{back}</header>'
          f'<script>const M={msgs};const m=new URLSearchParams(location.search).get("m");if(M[m])document.getElementById("why").textContent=M[m];</script>'))
    write("alerts/unsubscribe/index.html", page("Unsubscribe · Granite Docket", 2,
          '<header class="hd"><div class="eyebrow">Weekly email</div><h1>Unsubscribe</h1><p class="lede">Stop the Granite Docket weekly email?</p>'
          '<form method="post" action="/api/unsubscribe" id="uf"><input type="hidden" name="t" id="ut"><button type="submit">Unsubscribe</button></form></header>'
          '<script>document.getElementById("ut").value=new URLSearchParams(location.search).get("t")||"";</script>'))
    write("privacy/index.html", page("Privacy · Granite Docket", 1, """<header class="hd"><div class="eyebrow">Granite Docket</div><h1>Privacy</h1></header>
<section class="prose"><p>Granite Docket is run by StarCube, UNH Olson Center, Durham, NH 03824.</p>
<h2>The weekly email</h2><p>When you sign up we keep your email address, the topics and town you picked, and when you signed up, confirmed or left. That's all. We use it only to send the weekly email you asked for and to run the service. StarCube team members and contractors who are under a confidentiality agreement can see subscriber addresses in our internal tools, including our team chat. We never sell your address or share it outside StarCube, and it is not part of the public data this project publishes.</p>
<p>Nothing is sent until you confirm by clicking the link we email you. Every email has a one-click unsubscribe link; after you unsubscribe we keep only your address and the date, so we don't email you again. To have it deleted entirely, email jeremy@starcube.tech.</p>
<p>Emails are sent through SendGrid. We don't track opens or clicks.</p>
<h2>The site</h2><p>The site sets no cookies and runs no analytics. Our web server keeps standard access logs (address, page, time) for a short time to keep the service running. Fonts load from Google Fonts, which sees your address when your browser fetches them.</p>
<h2>Summaries</h2><p>Summaries and the green / neutral / red signals in the email are written by an AI model (Claude) from public meeting records. They are a reading of the record, not the town's words; open the linked record before relying on one.</p></section>""", "How Granite Docket handles your email address"))
