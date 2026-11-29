"""Build the GitHub Pages copy of the site as redirects to the Railway site (GD-28).

Every HTML page in docs/ becomes a small page that forwards to the same path on NEW_BASE, with a canonical link
so search engines move to the new address. Pages cannot send real 301s. Feeds, calendars, JSON and assets are
copied unchanged, so feed readers and calendar subscriptions on the old address keep updating.

  python pages_redirect.py docs _pages
"""
import html, os, shutil, sys

NEW_BASE = "https://granite-docket.up.railway.app/"

STUB = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Granite Docket has moved</title>
<link rel="canonical" href="{url}">
<meta http-equiv="refresh" content="0; url={url}">
<script>location.replace({js} + location.search + location.hash)</script>
</head><body>
<p>Granite Docket has moved to <a href="{url}">{url}</a>.</p>
</body></html>
"""


def build(src, dst):
    if os.path.exists(dst): shutil.rmtree(dst)
    pages = copied = 0
    for root, _, files in os.walk(src):
        rel_dir = os.path.relpath(root, src)
        os.makedirs(os.path.join(dst, rel_dir), exist_ok=True)
        for f in files:
            rel = os.path.normpath(os.path.join(rel_dir, f)).replace(os.sep, "/")
            out = os.path.join(dst, rel)
            if f.endswith(".html"):
                path = rel[:-len("index.html")] if f == "index.html" else rel
                url = NEW_BASE + path
                with open(out, "w", encoding="utf8") as fh:
                    fh.write(STUB.format(url=html.escape(url), js=repr(url)))
                pages += 1
            else:
                shutil.copy2(os.path.join(root, f), out)
                copied += 1
    with open(os.path.join(dst, "404.html"), "w", encoding="utf8") as fh:
        fh.write(STUB.format(url=NEW_BASE, js=repr(NEW_BASE)))
    print(f"{pages} redirect pages, {copied} files copied unchanged -> {dst}")


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else "docs", sys.argv[2] if len(sys.argv) > 2 else "_pages")
