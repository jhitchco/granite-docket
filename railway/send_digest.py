"""Email the alerts digest through the Twilio SendGrid HTTPS API (Railway Hobby blocks SMTP).

  python /app/railway/send_digest.py weekly|daily        run from the repo clone, after site.py

Reads SENDGRID_API_KEY, DIGEST_FROM (a SendGrid-verified sender) and DIGEST_TO (comma-separated) from the
environment, all set as Railway variables. Each recipient gets their own message, so nobody sees the others.
With any of them missing it prints the digest and sends nothing. DIGEST_DRY_RUN=1 prints without sending.
"""
import datetime as dt, os, subprocess, sys

import requests

SITE = "https://granitedocket.starcube.tech/alerts/"


def main(period):
    text = subprocess.run([sys.executable, "alerts.py", "digest", "--period", period],
                          capture_output=True, text=True, check=True, encoding="utf8").stdout
    body = f"{text.rstrip()}\n\nAlerts page and feeds: {SITE}\n"
    today = dt.date.today()
    subject = f"Granite Docket {period} digest, {today:%b} {today.day}, {today:%Y}"
    key, sender = os.environ.get("SENDGRID_API_KEY"), os.environ.get("DIGEST_FROM")
    to = [a.strip() for a in os.environ.get("DIGEST_TO", "").split(",") if a.strip()]
    if os.environ.get("DIGEST_DRY_RUN") == "1" or not (key and sender and to):
        if not os.environ.get("DIGEST_DRY_RUN"):
            print("digest: SENDGRID_API_KEY, DIGEST_FROM or DIGEST_TO not set; printing instead of sending")
        print(f"Subject: {subject}\n\n{body}")
        return 0
    payload = {
        "personalizations": [{"to": [{"email": a}]} for a in to],
        "from": {"email": sender, "name": "Granite Docket"},
        "subject": subject,
        "content": [{"type": "text/plain", "value": body}],
        "tracking_settings": {"click_tracking": {"enable": False}, "open_tracking": {"enable": False}},
    }
    r = requests.post("https://api.sendgrid.com/v3/mail/send", json=payload, timeout=30,
                      headers={"Authorization": f"Bearer {key}"})
    if r.status_code != 202:
        print(f"digest: SendGrid returned {r.status_code}: {r.text[:300]}")
        return 1
    print(f"digest: sent to {len(to)} recipient(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "weekly"))
