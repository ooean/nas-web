"""Deliver alerts by ntfy (phone push) and/or e-mail (SMTP). Stdlib only."""
import email.message
import smtplib
import ssl
import urllib.request


def send_ntfy(url, title, body, priority="default", tags="", click=""):
    headers = {"Title": title.encode("utf-8").decode("latin-1", "ignore") or "pi5 NAS",
               "Priority": priority, "Tags": tags, "User-Agent": "pi5-nas"}
    if click:
        headers["Click"] = click
    req = urllib.request.Request(url, data=body.encode(), method="POST", headers=headers)
    with urllib.request.urlopen(req, timeout=15) as r:
        r.read()


def send_email(cfg, title, body):
    msg = email.message.EmailMessage()
    msg["Subject"] = title
    msg["From"] = cfg.get("from") or cfg.get("username")
    msg["To"] = cfg["to"]
    msg.set_content(body)
    host, port, mode = cfg["host"], int(cfg.get("port") or 587), cfg.get("security", "starttls")
    ctx = ssl.create_default_context()
    if mode == "ssl":
        s = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=20)
        if mode == "starttls":
            s.starttls(context=ctx)
    try:
        if cfg.get("username"):
            s.login(cfg["username"], cfg.get("password", ""))
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


def deliver(cfg, title, body, priority="default", tags="", click=""):
    """Send through every configured channel. Returns a list of error strings."""
    errors = []
    if cfg.get("ntfy_url"):
        try:
            send_ntfy(cfg["ntfy_url"], title, body, priority, tags, click)
        except Exception as e:
            errors.append(f"ntfy: {e}")
    em = cfg.get("email") or {}
    if em.get("host") and em.get("to"):
        try:
            send_email(em, title, body + (f"\n\n{click}" if click else ""))
        except Exception as e:
            errors.append(f"email: {e}")
    return errors
