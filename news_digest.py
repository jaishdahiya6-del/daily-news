"""Daily news digest -> email. Config comes from environment variables (never hardcode keys).

Required env vars:  GMAIL_USER, GMAIL_APP_PASSWORD
Optional env var:   MAIL_TO (defaults to GMAIL_USER)
Scheduled run:      09:00 AM IST (03:30 UTC) via GitHub Actions cron
"""
import os
import sys
import json
import time
import html
import smtplib
import ssl
import urllib.request
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

CATEGORIES = ["Business", "Technology", "World", "US", "Sports", "Science", "Health", "Entertainment"]
PER_CAT = 5
SCHEDULE_IST = "09:00"  # 03:30 UTC in GitHub Actions cron ('30 3 * * *')


def fetch_news(retries=3):
    """OkSurf free Google News API - no API key needed. Returns {category: [articles]}."""
    req = urllib.request.Request(
        "https://ok.surf/api/v1/news-feed",
        headers={"accept": "application/json", "User-Agent": "daily-news-digest/1.0"},
    )
    last_err = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except Exception as e:  # network error, HTTP 403/429, bad JSON...
            last_err = e
            print(f"fetch attempt {attempt}/{retries} failed: {e}", file=sys.stderr)
            time.sleep(3 * attempt)
    sys.exit(f"Could not fetch news: {last_err}")


def build_html(data):
    parts = [
        '<div style="font-family:Arial,sans-serif;max-width:640px;margin:auto">',
        "<h2>Good morning! Aaj ki khabrein</h2>",
    ]
    for cat in CATEGORIES:
        items = data.get(cat, [])[:PER_CAT]
        if not items:
            continue
        parts.append(
            f'<h3 style="border-bottom:2px solid #eee;padding-bottom:4px">{html.escape(cat)}</h3>'
            '<ul style="padding-left:18px">'
        )
        for it in items:
            title = html.escape(it.get("title", ""))
            link = html.escape(it.get("link", "#"), quote=True)
            source = html.escape(it.get("source", ""))
            parts.append(
                f'<li style="margin:8px 0"><a href="{link}" style="text-decoration:none;color:#1a0dab">{title}</a> '
                f'<span style="color:#777">- {source}</span></li>'
            )
        parts.append("</ul>")
    parts.append("</div>")
    return "\n".join(parts)


def get_config():
    """Read + clean secrets. Fails early with a clear message if something is missing."""
    missing = [k for k in ("GMAIL_USER", "GMAIL_APP_PASSWORD") if not os.environ.get(k, "").strip()]
    if missing:
        sys.exit(
            "Missing environment variable(s): " + ", ".join(missing)
            + "\nAdd them in repo Settings > Secrets and variables > Actions, "
            "and map them in the workflow with an env: block."
        )
    user = os.environ["GMAIL_USER"].strip()
    pwd = os.environ["GMAIL_APP_PASSWORD"].replace(" ", "").strip()  # app passwords are shown with spaces
    to = os.environ.get("MAIL_TO", "").strip() or user
    return user, pwd, to


def send_email(body_html):
    user, pwd, to = get_config()

    msg = MIMEMultipart("alternative")
    msg["Subject"], msg["From"], msg["To"] = "Your Morning News", user, to
    msg.attach(MIMEText(body_html, "html"))
    raw = msg.as_string()
    ctx = ssl.create_default_context()

    def via_ssl_465():
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ctx, timeout=30) as s:
            s.login(user, pwd)
            s.sendmail(user, [to], raw)

    def via_starttls_587():
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as s:
            s.ehlo()
            s.starttls(context=ctx)
            s.ehlo()
            s.login(user, pwd)
            s.sendmail(user, [to], raw)

    try:
        via_ssl_465()
    except smtplib.SMTPAuthenticationError as e:
        sys.exit(f"Gmail rejected the login ({e.smtp_code}). Check GMAIL_USER and make a NEW app password.")
    except (smtplib.SMTPServerDisconnected, ConnectionError, TimeoutError, ssl.SSLError) as e:
        print(f"Port 465 failed ({e}); trying port 587...", file=sys.stderr)
        try:
            via_starttls_587()
        except smtplib.SMTPAuthenticationError as e2:
            sys.exit(f"Gmail rejected the login ({e2.smtp_code}). Check GMAIL_USER and make a NEW app password.")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--schedule":
        print(f"Scheduled IST: {SCHEDULE_IST} (UTC cron: 30 3 * * *)")
        sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--preview":  # python news_digest.py --preview sample.json
        with open(sys.argv[2], encoding="utf-8") as f:
            data = json.load(f)
        with open("preview.html", "w", encoding="utf-8") as f:
            f.write(build_html(data))
        print("preview.html written")
    else:
        send_email(build_html(fetch_news()))
        print("Sent")
