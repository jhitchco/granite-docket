"""Send one email through the SendGrid v3 HTTPS API (Railway Hobby blocks SMTP). Shared by send_digest.py and subscribe.py.

Granite Docket mail goes from MAIL_FROM (default jeremy@starcube.tech) with SENDGRID_STARCUBE_API_KEY, StarCube's
SendGrid key. Without that key it falls back to the original owner-only setup (DIGEST_FROM with SENDGRID_API_KEY).
Keys live only in Railway variables.
"""
import os

import requests

SITE = "https://granitedocket.starcube.tech"
POSTAL = "StarCube · UNH Olson Center, Durham, NH 03824"


def sender():
    """(api key, from address), or (None, None) when mail isn't set up."""
    if os.environ.get("SENDGRID_STARCUBE_API_KEY"):
        return os.environ["SENDGRID_STARCUBE_API_KEY"], os.environ.get("MAIL_FROM", "jeremy@starcube.tech")
    if os.environ.get("SENDGRID_API_KEY") and os.environ.get("DIGEST_FROM"):
        return os.environ["SENDGRID_API_KEY"], os.environ["DIGEST_FROM"]
    return None, None


def send(to, subject, text, html=None, headers=None):
    """Send to one address. Returns (ok, detail). Never raises for an HTTP error."""
    key, frm = sender()
    if not key: return False, "mail is not set up (no SendGrid key)"
    p = {"to": [{"email": to}]}
    if headers: p["headers"] = headers
    payload = {"personalizations": [p], "from": {"email": frm, "name": "Granite Docket"}, "subject": subject,
               "content": [{"type": "text/plain", "value": text}] + ([{"type": "text/html", "value": html}] if html else []),
               "tracking_settings": {"click_tracking": {"enable": False}, "open_tracking": {"enable": False}}}
    try:
        r = requests.post("https://api.sendgrid.com/v3/mail/send", json=payload, timeout=30, headers={"Authorization": f"Bearer {key}"})
    except requests.RequestException as e:
        return False, f"{type(e).__name__}"
    return r.status_code == 202, f"SendGrid {r.status_code}" + ("" if r.status_code == 202 else f": {r.text[:200]}")
