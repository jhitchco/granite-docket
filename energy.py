"""Energy topic page (GD-35): every energy subtopic on one map.

Towns are shaded by how many of their records match the chosen subtopics and time window, not by a stance: one town
can welcome solar and fight a pipeline. Nuclear keeps its own stance page (maps.topic_page); data centers too.
Subtopics are the keywords.json topics with "group": "energy"; records are hits that pass the site bar (score of at
least 8 with land-use words near the match). Called from site.py.
"""
import datetime as dt, json, os, re
import dates
import links
from report import shown

ROOT = os.path.dirname(os.path.abspath(__file__))
ORDER = ["solar", "battery_storage", "wind", "transmission", "community_power", "gas", "hydro", "nuclear", "ev_charging", "efficiency"]
PER_SUB = 5  # latest records listed per town and subtopic (the counts cover all of them)
DESC = ("Solar, battery storage, wind, transmission, community power, natural gas, hydropower, nuclear, EV charging and "
        "efficiency in New Hampshire town meetings: ordinances, applications, hearings and votes.")


# State House context for the Energy page (GD-40): public, sourced facts only (results as of 2026-11-11, bills, committees).
# No outreach notes, contacts or company material on this public page. Update by hand when results are certified and
# committee chairs are named.
STATEHOUSE = """<section class="callout statehouse" aria-label="Energy at the State House">
<h2>Energy at the State House, 2027</h2>
<p class="note">As of November 11, 2026, from unofficial results; recounts were underway and committee chairs are named after Organization Day.</p>
<div class="shgrid">
<div><b>NH House</b> 291 D · 108 R · 1 I (clerk's preliminary estimate). Speaker Packard lost his seat.</div>
<div><b>NH Senate</b> 15 D · 9 R, one seat short of a veto-proof majority.</div>
<div><b>Governor</b> Kelly Ayotte (R), re-elected. Vetoed HB 221 in May 2026 over ratepayer impact.</div>
<div><b>Executive Council</b> 5 D · 0 R. The Council confirms PUC and Department of Energy nominees.</div>
</div>
<p><b>What happens next.</b> Organization Day is December 2, 2026, when the House elects a Speaker and the Senate a President. Committee chairs follow, typically mid-December. The session opens in January 2027, and the two-year budget is due by July 2027. Energy bills go to House Science, Technology &amp; Energy and Senate Energy &amp; Natural Resources; both lose their 2025-26 chairs (Michael Vose resigned; Kevin Avard was defeated).</p>
<details><summary>The 2025-26 nuclear bills</summary><ul>
<li><b>HB 189</b> (signed July 2025): "clean energy" now includes nuclear. House vote 206-148.</li>
<li><b>HB 221</b> (utility advanced-nuclear power purchase agreements, net metering): passed both chambers, vetoed May 2026; override failed 152-167 on August 19, 2026.</li>
<li><b>HB 1738</b> (signed July 2026, Ch. 332): RGGI update plus nuclear coordinator duties and procurement.</li>
<li><b>HB 1775</b> (signed July 2026, Ch. 334): lets utilities own gas or nuclear units under 5 MW.</li>
<li><b>SB 447</b> (utility-owned advanced reactors): passed the Senate, killed in the House April 2026.</li>
<li><b>EO 2026-01</b>: Department of Energy nuclear roadmap; draft due September 2026, final by March 2028.</li>
</ul></details>
<p class="src">Sources: <a href="https://multistate.us/elections/results/new-hampshire-2026">MultiState NH 2026 results</a>, <a href="https://www.newsfromthestates.com/article/after-staggering-legislative-upset-democrats-and-republicans-process-new-reality-concord">New Hampshire Bulletin</a>, <a href="https://fastdemocracy.com/bill/nh/2026/bills/NHB00012676/">HB 189</a>, <a href="https://fastdemocracy.com/bill/nh/2026/bills/NHB00014953/">HB 221</a>, <a href="https://fastdemocracy.com/bill/nh/2026/bills/NHB00014261/">HB 1738</a>, <a href="https://fastdemocracy.com/bill/nh/2026/bills/NHB00014174/">HB 1775</a>, <a href="https://www.nhpr.org/environment/2026-06-10/nuclear-power-dominated-energy-debate-statehouse-bills-head-to-ayotte-desk">NHPR, June 10</a>, <a href="https://www.nhpr.org/politics/2026-08-26/nuclear-energy-why-now-newhampshire-nh">NHPR, August 26</a>. Verify against the Secretary of State's certified results.</p>
</section>"""


def subtopics():
    kw = json.load(open(os.path.join(ROOT, "keywords.json"), encoding="utf8"))["topics"]
    subs = [k for k in ORDER if kw.get(k, {}).get("group") == "energy"]
    return subs, {k: re.sub(r"\s*/.*", "", kw[k]["label"]) for k in subs}


def records(conn, subs, today):
    recs, seen = {}, set()
    q = f"""SELECT h.topic,d.town,d.board,d.doc_type,d.meeting_date,d.title,d.url,h.snippets,d.sha256,h.score,h.zoning_context,h.terms
            FROM hits h JOIN documents d ON d.id=h.doc_id
            WHERE h.topic IN ({",".join("?" * len(subs))}) AND d.error IS NULL ORDER BY length(d.url)"""
    for topic, town, board, typ, date, title, url, snips, sha, score, z, terms in conn.execute(q, subs):
        if not shown(topic, score, z, terms): continue
        if (town, topic, sha) in seen: continue  # one file posted at several URLs
        seen.add((town, topic, sha))
        recs.setdefault(town, []).append(dict(s=topic, board=board, type=typ, date=dates.meeting(date, typ, today), title=title, url=links.public(url, town),
                                              snip=(json.loads(snips or "[]") or [None])[0]))
    return recs


def page(conn, e, slug, BOARD):
    """Returns (body, towns, records, records in the last 90 days or upcoming, top towns)."""
    subs, short = subtopics()
    today = dt.date.today()
    d30, d90 = (today - dt.timedelta(30)).isoformat(), (today - dt.timedelta(90)).isoformat()
    T, cards = {}, []
    for town, rs in records(conn, subs, today).items():
        rs.sort(key=lambda x: x["date"] or "", reverse=True)
        cnt = {s: [0, 0, 0] for s in subs}  # all time, last 90 days, last 30 days (upcoming meetings count as recent)
        for r in rs:
            c = cnt[r["s"]]; c[0] += 1
            if (r["date"] or "") >= d90: c[1] += 1
            if (r["date"] or "") >= d30: c[2] += 1
        T[town] = {s: v for s, v in cnt.items() if v[0]}
        cards.append((town, rs, cnt, next((r["date"] for r in rs if r["date"]), "")))
    cards.sort(key=lambda c: (len(c[1]), c[3]), reverse=True)

    def snip(s):
        if not s: return ""
        return f'<p class="snip">…{e(s.get("pre", "")[-110:])}<mark>{e(s.get("hit", ""))}</mark>{e(s.get("post", "")[:110])}…</p>'

    def card(town, rs, cnt, last):
        chips = "".join(f'<span class="echip" data-s="{s}">{e(short[s])} <b>{cnt[s][0]}</b></span>' for s in subs if cnt[s][0])
        items = []
        for s in subs:
            for r in [r for r in rs if r["s"] == s][:PER_SUB]:
                items.append((r["date"] or "", f"""<li data-s="{s}" data-d="{e(r["date"] or "")}"><span class="d">{e(dates.nice(r["date"]) if r["date"] else "undated")}</span> <span class="etag">{e(short[s])}</span> <span class="b">{e(BOARD.get(r["board"], r["board"] or ""))} · {e(r["type"] or "")}</span>
<a href="{e(r["url"])}" target="_blank" rel="noopener">{e((r["title"] or r["url"]).replace(" | ", " · ")[:140])}</a>{snip(r["snip"])}</li>"""))
        items.sort(key=lambda x: x[0], reverse=True)
        n = len(rs)
        return f"""<article class="tcardx" id="t-{slug(town)}" data-town="{e(town)}" data-last="{e(last)}" data-n="{n}">
<div class="th"><h3><a href="../../towns/{slug(town)}/index.html">{e(town)}</a></h3><span class="act"><b class="vn">{n}</b> records in view · latest {e(dates.nice(last) if last else "undated")}</span></div>
<div class="echips">{chips}</div>
<details><summary>Latest records</summary><ol class="docs">{"".join(x[1] for x in items)}</ol><p class="note">Up to {PER_SUB} most recent per subtopic.</p></details></article>"""

    nrec = sum(len(c[1]) for c in cards)
    n90 = sum(v[1] for c in cards for v in c[2].values())
    tot = {s: sum(T[t].get(s, [0])[0] for t in T) for s in subs}
    schips = "".join(f'<button type="button" class="fchip echip" data-s="{s}" aria-pressed="false">{e(short[s])} <b>{tot[s]}</b></button>' for s in subs if tot[s])
    wins = "".join(f'<button type="button" class="mchip" data-w="{w}" aria-pressed="{"true" if w == 0 else "false"}">{lab}</button>'
                   for w, lab in ((2, "Last 30 days"), (1, "Last 90 days"), (0, "All time")))
    body = f"""<header class="hd"><div class="eyebrow">Topic · New Hampshire · public record</div><h1>Energy</h1><p class="lede">{e(DESC)}</p>
<p class="note">A town is shaded by how many of its records match the subtopics and time window you pick, not by a stance: one town can welcome solar and fight a pipeline. For where towns stand on nuclear, see the <a href="../nuclear/index.html">nuclear page</a>; data centers have <a href="../data-centers/index.html">their own page</a>.</p></header>
<div class="stats"><div><b>{len(cards)}</b><span>towns with energy records</span></div><div><b>{nrec:,}</b><span>records</span></div>
<div><b>{n90:,}</b><span>for meetings in the last 90 days or coming up</span></div><div><b>{sum(1 for s in subs if tot[s])}</b><span>subtopics</span></div></div>
{STATEHOUSE}
<section class="mapsplit">
 <div class="mappanel"><div class="mctl" id="mctl"></div><svg class="nhmap" id="map" role="img" aria-label="Map of New Hampshire towns shaded by energy records"></svg>
  <div class="elegend" id="elegend"></div><p class="mhint">Scroll or pinch to zoom, drag to move. Click a town to jump to it.</p></div>
 <div class="mapside"><h2>Filter</h2>
  <div class="wins" id="wins" role="group" aria-label="Time window">{wins}</div>
  <p class="note" id="wnote"></p>
  <div class="fchips" id="schips">{schips}</div>
  <p class="note">Click subtopics to narrow the map and list; none picked means all. Windows count meetings in the last 30 or 90 days plus upcoming ones.</p>
  <div class="lctl"><input type="search" id="q" placeholder="Find a town" aria-label="Find a town"><select id="sort" aria-label="Sort towns"><option value="n">Most records in view</option><option value="recent">Most recent</option><option value="az">A–Z</option></select></div></div>
</section>
<section><h2>Town by town</h2><div class="tlist" id="tlist">{"".join(card(*c) for c in cards) or '<p class="empty">No energy records yet.</p>'}</div></section>
<script src="../../assets/nh-towns.js"></script><script src="../../assets/mapkit.js"></script>
<script>window.ENERGY={{T:{json.dumps(T, separators=(",", ":"))},D30:"{d30}",D90:"{d90}"}};</script><script src="../../assets/energy.js?v={today:%Y%m%d}"></script>"""
    return body, len(cards), nrec, n90, [c[0] for c in cards[:4]]
