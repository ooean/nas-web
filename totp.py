"""RFC 6238 time-based one-time passwords (Google Authenticator & co.), stdlib only."""
import base64
import hashlib
import hmac
import secrets
import struct
import time
import urllib.parse

STEP = 30


def new_secret():
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret, counter):
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return "%06d" % ((struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 1_000_000)


def verify(secret, code, last_counter=0, now=None):
    """Return the matching time counter (store it to stop replays), or None."""
    code = "".join(c for c in str(code) if c.isdigit())
    if len(code) != 6:
        return None
    now_c = int((now or time.time()) // STEP)
    for c in (now_c - 1, now_c, now_c + 1):
        if c > last_counter and hmac.compare_digest(_code(secret, c), code):
            return c
    return None


def uri(secret, account, issuer):
    label = urllib.parse.quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={urllib.parse.quote(issuer)}&digits=6&period={STEP}"
