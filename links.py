"""Public links for records.

Hand-imported files (import_inbox.py, GD-29) are stored with a url of inbox://<Town>/<file>, which no browser can open.
Pages, alerts, the digest and calendars link those to the town's own records page (PAGES) or, failing that, its home
page from towns.json. hits.csv keeps the stored url (Mettison keys on it).
"""
import json, os

ROOT = os.path.dirname(os.path.abspath(__file__))
PAGES = {  # records pages for towns whose files were added by hand
    "Weare": "https://www.wearenh.gov/minutes-and-agendas",
}
_home = None


def public(url, town):
    global _home
    if not url or not url.startswith("inbox://"): return url
    if _home is None:
        try:
            _home = {t["name"]: t.get("final_url") or t.get("website") for t in json.load(open(os.path.join(ROOT, "towns.json"), encoding="utf8"))}
        except (OSError, ValueError):
            _home = {}
    return PAGES.get(town) or _home.get(town) or url
