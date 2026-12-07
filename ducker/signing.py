"""Checks that an update was signed by the app's publisher (minisign format, Ed25519).

The SHA-256 file only proves a download arrived intact; anyone able to publish a release could
publish a matching hash. A signature made with a private key that never leaves the publisher's own
PC (never GitHub) proves who made the release. The matching public key is built into the app
(UPDATE_PUBKEY in version.py), so a stolen GitHub token alone can't ship an update.

Files are made with the standard minisign tool:  minisign -S -s <secret key> -m <file>
"""
from __future__ import annotations

import base64
import hashlib


class SignatureError(Exception):
    pass


def _b64(text: str, size: int, what: str) -> bytes:
    try:
        raw = base64.b64decode(text.strip(), validate=True)
    except ValueError as exc:
        raise SignatureError(f"The {what} isn't valid.") from exc
    if len(raw) != size:
        raise SignatureError(f"The {what} isn't valid.")
    return raw


def parse_public_key(text: str) -> tuple[bytes, bytes]:
    """Accepts the base64 line from minisign.pub (or the whole file). Returns (key id, key)."""
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    lines = [ln for ln in lines if not ln.lower().startswith("untrusted comment:")]
    if len(lines) != 1:
        raise SignatureError("The built-in update key isn't valid.")
    raw = _b64(lines[0], 42, "built-in update key")
    if raw[:2] != b"Ed":
        raise SignatureError("The built-in update key isn't an Ed25519 minisign key.")
    return raw[2:10], raw[10:]


def verify(data: bytes, sig_text: str, public_key: str) -> str:
    """Raises SignatureError unless sig_text is a valid minisign signature of data by public_key.
    Returns the signature's trusted comment."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    key_id, key = parse_public_key(public_key)
    lines = sig_text.replace("\r\n", "\n").split("\n")
    if len(lines) < 4 or not lines[2].startswith("trusted comment: "):
        raise SignatureError("The update's signature file isn't valid.")
    sig = _b64(lines[1], 74, "update's signature")
    algo, sig_key_id, signature = sig[:2], sig[2:10], sig[10:]
    trusted = lines[2][len("trusted comment: "):]
    global_sig = _b64(lines[3], 64, "update's signature")
    if sig_key_id != key_id:
        raise SignatureError("The update was signed with a different key, so it won't be installed.")
    if algo == b"ED":        # current minisign: signs a BLAKE2b-512 hash of the file
        message = hashlib.blake2b(data, digest_size=64).digest()
    elif algo == b"Ed":      # legacy minisign: signs the file itself
        message = data
    else:
        raise SignatureError("The update's signature uses an unknown method.")
    pub = Ed25519PublicKey.from_public_bytes(key)
    try:
        pub.verify(signature, message)
        pub.verify(global_sig, signature + trusted.encode("utf-8"))
    except InvalidSignature as exc:
        raise SignatureError("The update's signature doesn't match, so it won't be installed.") from exc
    return trusted
