"""Sign-up service for the weekly Granite Docket email (GD-22). Caddy sends /api/* here (Caddyfile); start.sh runs it.

  POST /api/subscribe        email, groups (housing, energy, nuclear, data_center), optional town -> confirmation email
  GET  /api/confirm?t=...    double opt-in: the address starts getting the weekly email only after this
  GET  /api/unsubscribe?t=   -> the unsubscribe page (a button), so link scanners can't unsubscribe anyone
  POST /api/unsubscribe?t=   unsubscribe; also RFC 8058 one-click (List-Unsubscribe-Post) from mail clients

Addresses live only in SUBSCRIBERS_DB (default /data/subscribers.db on the Railway volume): never in git, never in
nh_meetings.db (whose backup is public). Standard library only, so it runs from the image without the repo clone.
Answers are redirects to static pages under /alerts/ that alerts.py writes. Logs never print addresses.
"""
import datetime as dt, hashlib, ipaddress, json, os, re, secrets, sqlite3, sys, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mail

DB = os.environ.get("SUBSCRIBERS_DB", "/data/subscribers.db")
PORT = int(os.environ.get("SUBSCRIBE_PORT", "8081"))
GROUPS = {"nuclear": "Nuclear", "energy": "Energy", "data_center": "Data centers", "housing": "Housing"}  # digest.GROUPS order
EMAIL = re.compile(r"^[^@\s<>\"',;]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$")
_lock = threading.Lock()
_hits = {}  # rate limits, in memory: key -> [timestamps]


def towns():
    for p in (os.environ.get("TOWNS_JSON", ""), "/data/repo/towns.json", os.path.join(os.path.dirname(__file__), "..", "towns.json")):
        if p and os.path.exists(p):
            return {t["name"] for t in json.load(open(p, encoding="utf8"))}
    return None


TOWNS = towns()


def db():
    c = sqlite3.connect(DB, timeout=30)
    c.execute("""CREATE TABLE IF NOT EXISTS subscribers(email TEXT PRIMARY KEY, status TEXT, groups TEXT, town TEXT,
                 pgroups TEXT, ptown TEXT, ctoken TEXT, utoken TEXT, created_at TEXT, confirm_sent_at TEXT,
                 confirmed_at TEXT, unsubscribed_at TEXT)""")
    return c


def now(): return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
def tag(email): return hashlib.sha256(email.encode()).hexdigest()[:10]  # for logs


def limited(key, n, per):
    t = time.time()
    with _lock:
        q = [x for x in _hits.get(key, []) if t - x < per]
        if len(q) >= n: _hits[key] = q; return True
        q.append(t); _hits[key] = q
        return False


def slack(text):
    """One line to #granitedocket (SLACK_WEBHOOK_URL), in the background so a slow Slack never delays the page."""
    url = os.environ.get("SLACK_WEBHOOK_URL")
    if not url: return
    def go():
        try:
            req = urllib.request.Request(url, data=json.dumps({"text": text}).encode(), headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:
            print(f"slack: {type(e).__name__}", flush=True)
    threading.Thread(target=go, daemon=True).start()


def confirm_mail(email, groups, town, token):
    link = f"{mail.SITE}/api/confirm?t={token}"
    what = ", ".join(GROUPS[g] for g in groups) + (f", for {town}" if town else ", for every town")
    text = (f"Please confirm your Granite Docket weekly email.\n\nYou asked for: {what}.\n\nConfirm: {link}\n\n"
            "If you didn't ask for this, ignore this email and nothing will be sent.\n\n"
            f"Granite Docket, {mail.POSTAL}\nPrivacy: {mail.SITE}/privacy/\n")
    html = (f'<div style="font:15px/1.5 -apple-system,Segoe UI,Arial,sans-serif;color:#18201d;max-width:560px">'
            f"<p>Please confirm your Granite Docket weekly email.</p><p>You asked for: <b>{what}</b>.</p>"
            f'<p><a href="{link}" style="background:#1f5c4a;color:#fff;padding:10px 16px;border-radius:4px;text-decoration:none">Confirm my email</a></p>'
            "<p style=\"color:#5b6862\">If you didn't ask for this, ignore this email and nothing will be sent.</p>"
            f'<p style="color:#5b6862;font-size:12px">Granite Docket, {mail.POSTAL} · <a href="{mail.SITE}/privacy/">Privacy</a></p></div>')
    return mail.send(email, "Confirm your Granite Docket weekly email", text, html)


def subscribe(form, ip):
    if form.get("website", [""])[0]: return "thanks"  # honeypot: bots fill every field; say thanks, do nothing
    email = form.get("email", [""])[0].strip().lower()
    groups = [g for g in GROUPS if g in form.get("groups", [])]
    if "energy" in groups and "nuclear" in groups: groups.remove("nuclear")  # energy includes nuclear
    town = form.get("town", [""])[0].strip()[:60]
    if not EMAIL.match(email) or len(email) > 254: return "oops?m=email"
    if not groups: return "oops?m=groups"
    if town and TOWNS is not None and town not in TOWNS: return "oops?m=town"
    if (ip and limited(("ip", ip), 10, 3600)) or limited("all", 300, 3600): return "oops?m=busy"
    c = db()
    row = c.execute("SELECT status, confirm_sent_at FROM subscribers WHERE email=?", (email,)).fetchone()
    if row and row[1] and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(row[1])).total_seconds() < 3600:
        return "thanks"  # a confirmation went out in the last hour; don't send another
    token = secrets.token_urlsafe(24)
    if row:  # existing address: new choices wait for confirmation; a confirmed subscription keeps running meanwhile
        c.execute("UPDATE subscribers SET pgroups=?, ptown=?, ctoken=?, confirm_sent_at=?, status=CASE WHEN status='confirmed' THEN status ELSE 'pending' END WHERE email=?",
                  (",".join(groups), town, token, now(), email))
    else:
        c.execute("INSERT INTO subscribers(email,status,pgroups,ptown,ctoken,utoken,created_at,confirm_sent_at) VALUES(?,?,?,?,?,?,?,?)",
                  (email, "pending", ",".join(groups), town, token, secrets.token_urlsafe(24), now(), now()))
    c.commit()
    ok, detail = confirm_mail(email, groups, town, token)
    print(f"subscribe {tag(email)} groups={','.join(groups)} town={town or '-'} confirm mail: {detail}", flush=True)
    return "thanks" if ok else "oops?m=mail"


def confirm(token):
    c = db()
    row = c.execute("SELECT email FROM subscribers WHERE ctoken=?", (token,)).fetchone() if token else None
    if not row: return "oops?m=link"
    c.execute("""UPDATE subscribers SET status='confirmed', groups=pgroups, town=ptown, pgroups=NULL, ptown=NULL, ctoken=NULL,
                 confirmed_at=?, unsubscribed_at=NULL, utoken=COALESCE(utoken, ?) WHERE email=?""", (now(), secrets.token_urlsafe(24), row[0]))
    c.commit()
    print(f"confirm {tag(row[0])}", flush=True)
    g, town, n = c.execute("SELECT groups, town, (SELECT count(*) FROM subscribers WHERE status='confirmed') FROM subscribers WHERE email=?", (row[0],)).fetchone()
    what = ", ".join(GROUPS[x] for x in GROUPS if x in (g or "").split(","))
    # #granitedocket is private to StarCube people under NDA, as the privacy page says (Jeremy, 2026-11-30)
    slack(f":envelope_with_arrow: New weekly email subscriber: {row[0]} ({what}, {town or 'every town'}). {n} confirmed in all.")
    return "confirmed"


def unsubscribe(token):
    c = db()
    row = c.execute("SELECT email FROM subscribers WHERE utoken=?", (token,)).fetchone() if token else None
    if not row: return "oops?m=link"
    # keep only what is needed to honor the opt-out
    c.execute("UPDATE subscribers SET status='unsubscribed', groups=NULL, town=NULL, pgroups=NULL, ptown=NULL, ctoken=NULL, unsubscribed_at=? WHERE email=?",
              (now(), row[0]))
    c.commit()
    print(f"unsubscribe {tag(row[0])}", flush=True)
    return "unsubscribed"


class H(BaseHTTPRequestHandler):
    server_version = "granite-docket-subscribe"

    def go(self, page, code=303):
        self.send_response(code)
        self.send_header("Location", f"/alerts/{page.split('?')[0]}/" + ("?" + page.split("?", 1)[1] if "?" in page else ""))
        self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", "0"); self.end_headers()

    def ip(self):
        # the rightmost public address in X-Forwarded-For is the one Railway's edge saw; earlier entries can be forged
        for a in reversed([x.strip() for x in (self.headers.get("X-Forwarded-For") or "").split(",") if x.strip()]):
            try:
                if ipaddress.ip_address(a).is_global: return a
            except ValueError:
                continue
        return None

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 4096: return None
        return parse_qs(self.rfile.read(n).decode("utf8", "replace"), keep_blank_values=True)

    def do_GET(self):
        u = urlparse(self.path); t = parse_qs(u.query).get("t", [""])[0][:64]
        if u.path == "/api/confirm": return self.go(confirm(t))
        if u.path == "/api/unsubscribe": return self.go(f"unsubscribe?t={t}")
        if u.path == "/api/health": self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok"); return
        self.send_error(404)

    def do_POST(self):
        u = urlparse(self.path); form = self.body()
        if form is None: return self.send_error(413)
        if u.path == "/api/subscribe": return self.go(subscribe(form, self.ip()))
        if u.path == "/api/unsubscribe":
            t = (parse_qs(u.query).get("t") or form.get("t") or [""])[0][:64]
            res = unsubscribe(t)
            if "List-Unsubscribe" in form:  # one-click from a mail client: no redirect, just 200
                self.send_response(200 if res == "unsubscribed" else 400); self.send_header("Content-Length", "0"); self.end_headers(); return
            return self.go(res)
        self.send_error(404)

    def log_message(self, fmt, *args):  # the default log prints query strings (tokens); keep it quiet
        pass


if __name__ == "__main__":
    db().close()
    print(f"subscribe: listening on 127.0.0.1:{PORT}, database {DB}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
