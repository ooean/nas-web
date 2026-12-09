"""Minimal WebAuthn (passkeys) relying party: registration + assertion verification.

Supports ES256 (-7), EdDSA (-8) and RS256 (-257) keys; attestation is not checked
("none"), which is what passkey providers send by default.
Needs python3-cryptography for signature checks."""
import base64
import hashlib
import json
import struct

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa


class WebAuthnError(Exception):
    pass


def b64u(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64u(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ---------------------------------------------------------------- CBOR (decode only)

def cbor_decode(data):
    val, off = _cbor(data, 0)
    return val, off


def _cbor(d, i):
    ib = d[i]
    major, info = ib >> 5, ib & 0x1F
    i += 1
    if info < 24:
        arg = info
    elif info == 24:
        arg = d[i]; i += 1
    elif info == 25:
        arg = struct.unpack(">H", d[i:i + 2])[0]; i += 2
    elif info == 26:
        arg = struct.unpack(">I", d[i:i + 4])[0]; i += 4
    elif info == 27:
        arg = struct.unpack(">Q", d[i:i + 8])[0]; i += 8
    else:
        raise WebAuthnError("unsupported CBOR")
    if major == 0:
        return arg, i
    if major == 1:
        return -1 - arg, i
    if major == 2:
        return bytes(d[i:i + arg]), i + arg
    if major == 3:
        return bytes(d[i:i + arg]).decode(), i + arg
    if major == 4:
        out = []
        for _ in range(arg):
            v, i = _cbor(d, i)
            out.append(v)
        return out, i
    if major == 5:
        out = {}
        for _ in range(arg):
            k, i = _cbor(d, i)
            v, i = _cbor(d, i)
            out[k] = v
        return out, i
    if major == 7:
        return {20: False, 21: True, 22: None}.get(info), i
    raise WebAuthnError("unsupported CBOR")


# ---------------------------------------------------------------- keys

def cose_to_json(cose):
    """Store a COSE public key as JSON-friendly dict."""
    kty, alg = cose.get(1), cose.get(3)
    if kty == 2 and alg == -7:
        return {"alg": -7, "x": b64u(cose[-2]), "y": b64u(cose[-3])}
    if kty == 1 and alg == -8:
        return {"alg": -8, "x": b64u(cose[-2])}
    if kty == 3 and alg == -257:
        return {"alg": -257, "n": b64u(cose[-1]), "e": b64u(cose[-2])}
    raise WebAuthnError(f"unsupported key type (kty {kty}, alg {alg})")


def verify_sig(key, sig, data):
    try:
        if key["alg"] == -7:
            x, y = int.from_bytes(unb64u(key["x"]), "big"), int.from_bytes(unb64u(key["y"]), "big")
            ec.EllipticCurvePublicNumbers(x, y, ec.SECP256R1()).public_key().verify(sig, data, ec.ECDSA(hashes.SHA256()))
        elif key["alg"] == -8:
            ed25519.Ed25519PublicKey.from_public_bytes(unb64u(key["x"])).verify(sig, data)
        elif key["alg"] == -257:
            n, e = int.from_bytes(unb64u(key["n"]), "big"), int.from_bytes(unb64u(key["e"]), "big")
            rsa.RSAPublicNumbers(e, n).public_key().verify(sig, data, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise WebAuthnError("unsupported algorithm")
    except InvalidSignature:
        raise WebAuthnError("signature check failed")


# ---------------------------------------------------------------- ceremonies

def _client_data(raw, typ, challenge, origin):
    try:
        cd = json.loads(raw)
    except ValueError:
        raise WebAuthnError("bad client data")
    if cd.get("type") != typ:
        raise WebAuthnError("wrong ceremony type")
    if cd.get("challenge") != challenge:
        raise WebAuthnError("challenge mismatch")
    if cd.get("origin") != origin:
        raise WebAuthnError(f"origin mismatch ({cd.get('origin')})")
    return cd


def _auth_data(ad, rp_id):
    if len(ad) < 37:
        raise WebAuthnError("bad authenticator data")
    if ad[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise WebAuthnError("wrong site (rpId)")
    flags = ad[32]
    if not flags & 0x01:
        raise WebAuthnError("user presence missing")
    if not flags & 0x04:
        raise WebAuthnError("user verification missing")
    return flags, struct.unpack(">I", ad[33:37])[0]


def verify_registration(resp, challenge, origin, rp_id):
    """resp: {clientDataJSON, attestationObject} (base64url). Returns credential dict."""
    _client_data(unb64u(resp["clientDataJSON"]), "webauthn.create", challenge, origin)
    att, _ = cbor_decode(unb64u(resp["attestationObject"]))
    ad = att.get("authData") or b""
    flags, count = _auth_data(ad, rp_id)
    if not flags & 0x40:
        raise WebAuthnError("no credential in response")
    clen = struct.unpack(">H", ad[53:55])[0]
    cred_id = ad[55:55 + clen]
    cose, _ = cbor_decode(ad[55 + clen:])
    return {"id": b64u(cred_id), "key": cose_to_json(cose), "count": count,
            "backed_up": bool(flags & 0x10)}


def verify_assertion(resp, cred, challenge, origin, rp_id):
    """resp: {clientDataJSON, authenticatorData, signature}. Returns new sign count."""
    raw_cd = unb64u(resp["clientDataJSON"])
    _client_data(raw_cd, "webauthn.get", challenge, origin)
    ad = unb64u(resp["authenticatorData"])
    _, count = _auth_data(ad, rp_id)
    verify_sig(cred["key"], unb64u(resp["signature"]), ad + hashlib.sha256(raw_cd).digest())
    if count and cred.get("count") and count <= cred["count"]:
        raise WebAuthnError("this passkey looks cloned (counter went backwards)")
    return count
