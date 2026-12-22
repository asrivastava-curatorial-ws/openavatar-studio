"""Making friends with a Runner on the network. Used on both sides.

The Runner shows a code. Whoever types it into the Studio proves that he stands in front of the kiosk. Both sides mix the code with
the Runner's encryption key as they see it, so nobody in between can pretend to be the other one, and the code itself is never sent.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import ssl
import time
from pathlib import Path

LETTERS = "ACDEFGHJKLMNPQRTUVWXY34679"  # nothing that can be mistaken for something else
VALID, TRIES = 600.0, 5


def tidy(code: str) -> str:
    return "".join(c for c in code.upper() if c in LETTERS)


def stretch(code: str, nonce: str) -> bytes:
    return hashlib.scrypt(tidy(code).encode(), salt=nonce.encode(), n=2**15, r=8, p=1, maxmem=80 * 1024 * 1024, dklen=32)


def proof(key: bytes, side: str, identity: str, nonce: str) -> str:
    return hmac.new(key, f"{side}|{identity}|{nonce}".encode(), hashlib.sha256).hexdigest()


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def identity(cert: bytes) -> str:
    """The fingerprint of the encryption key in a certificate (PEM or DER). It stays the same when the certificate is renewed."""
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    c = x509.load_pem_x509_certificate(cert) if cert.lstrip().startswith(b"-----") else x509.load_der_x509_certificate(cert)
    return hashlib.sha256(c.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)).hexdigest()


def trusting(cert_pem: str) -> ssl.SSLContext:
    """Accepts this one certificate and no other."""
    ctx = ssl.create_default_context(cadata=cert_pem)
    ctx.check_hostname = False
    ctx.verify_flags |= ssl.VERIFY_X509_PARTIAL_CHAIN
    return ctx


class Door:
    """The Runner's side: open for ten minutes after somebody has asked for a code."""

    def __init__(self, cert: Path):
        self._cert = cert
        self.code, self.nonce, self._until, self._wrong = "", "", 0.0, 0

    @property
    def is_open(self) -> bool:
        return bool(self.code) and time.monotonic() < self._until and self._wrong < TRIES

    @property
    def left(self) -> int:
        return max(0, round(self._until - time.monotonic())) if self.is_open else 0

    def open(self) -> str:
        c = "".join(secrets.choice(LETTERS) for _ in range(8))
        self.code, self.nonce, self._until, self._wrong = f"{c[:4]}-{c[4:]}", secrets.token_hex(16), time.monotonic() + VALID, 0
        return self.code

    def shut(self) -> None:
        self.code = ""

    def enter(self, nonce: str, given: str) -> str | None:
        """The answer to a correct proof, or None."""
        if not self.is_open or not hmac.compare_digest(nonce, self.nonce):
            return None
        key, me = stretch(self.code, self.nonce), identity(self._cert.read_bytes())
        if not hmac.compare_digest(given, proof(key, "studio", me, self.nonce)):
            self._wrong += 1
            return None
        self.shut()
        return proof(key, "runner", me, nonce)
