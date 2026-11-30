"""Meeting dates versus the date Granite Docket found a document.

A document's meeting_date is the meeting it is for, read from its title, file name or text. It is not when the town
posted it: an agenda or hearing notice goes up a week or more before the meeting, and minutes weeks after. The site
shows both where they differ, and lists upcoming meetings apart from the ones already held.

fetched_at is when the crawler first stored the document. Every town's first crawl stores its whole back catalog at
once, so that date only says "newly posted" for documents found on a later crawl (see first_crawl).
"""
import datetime as dt

AHEAD_MAX = 120  # a meeting date further out than this is almost always a misread file name (SEL120227.pdf as 2027-12-02)


def meeting(date, typ=None, today=None):
    """The meeting date if it is believable, else None."""
    if not date: return None
    today = today or dt.date.today()
    if date > (today + dt.timedelta(AHEAD_MAX)).isoformat(): return None
    if typ == "minutes" and date > today.isoformat(): return None  # minutes come after the meeting
    return date


def first_crawl(conn):
    """The day each town's first crawl ran, by town."""
    return dict(conn.execute("SELECT town,min(substr(fetched_at,1,10)) FROM documents WHERE fetched_at IS NOT NULL GROUP BY town"))


def found(fetched_at, town, first):
    """The day a document was first found, only when that is news (a later crawl than the town's first)."""
    d = (fetched_at or "")[:10]
    return d if d and d > (first.get(town) or "") else None


def nice(date):
    """2026-12-16 -> Dec 16, 2026"""
    try: d = dt.date.fromisoformat(date)
    except (TypeError, ValueError): return date or ""
    return f"{d:%b} {d.day}, {d.year}"
