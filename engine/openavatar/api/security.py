"""Who may do what: the curator (admin), a display (its own token), and nobody else."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import os
import secrets
import socket
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil
from fastapi import HTTPException, Request, Response

from ..paths import Paths, atomic_write

COOKIE = "openavatar_admin"
SESSION_HOURS = 12


class Gate:
    def __init__(self, paths: Paths):
        self._file = paths.token
        self.token = os.environ.get("OPENAVATAR_TOKEN") or self._load()
        self._pin_file = paths.projects / "admin.pin"
        self._tries: dict[str, list[float]] = {}
        self.at_home = False  # in the Runner's browser mode: whoever sits at this PC may open the set-up while there is no PIN

    def _load(self) -> str:
        try:
            t = self._file.read_text().strip()
            if len(t) >= 32:
                return t
        except OSError:
            pass
        t = secrets.token_urlsafe(32)
        atomic_write(self._file, t, 0o600)
        return t

    # sessions: "expiry.signature", nothing to store -------------------------------------------------
    def new_session(self) -> str:
        until = str(int(time.time() + SESSION_HOURS * 3600))
        return f"{until}.{self._sign(until)}"

    def _sign(self, until: str) -> str:
        pin = self._pin_file.read_text() if self._pin_file.exists() else ""  # a new PIN ends all old sessions
        return hmac.new(self.token.encode(), f"{until}|{pin}".encode(), hashlib.sha256).hexdigest()

    def valid_session(self, value: str | None) -> bool:
        until, _, sig = (value or "").partition(".")
        return until.isdigit() and int(until) > time.time() and hmac.compare_digest(sig, self._sign(until))

    def valid_key(self, value: str | None) -> bool:
        return bool(value) and hmac.compare_digest(str(value).encode(), self.token.encode())

    # PIN for other devices --------------------------------------------------------------------------
    @property
    def has_pin(self) -> bool:
        return self._pin_file.exists()

    def is_home(self, request: Request) -> bool:
        return self.at_home and not self.has_pin and request.client is not None and request.client.host in ("127.0.0.1", "::1")

    def welcome(self, r: Response, request: Request) -> None:
        r.set_cookie(COOKIE, self.new_session(), max_age=SESSION_HOURS * 3600, httponly=True, samesite="strict", secure=request.url.scheme == "https", path="/")

    def change_pin(self, pin: str, request: Request, r: Response) -> None:
        """Everybody else has to sign in again, but not whoever changed it."""
        here = self.valid_session(request.cookies.get(COOKIE))
        self.set_pin(pin)
        if here:
            self.welcome(r, request)

    def set_pin(self, pin: str) -> None:
        if not pin:
            self._pin_file.unlink(missing_ok=True)
            return
        if len(pin) < 6:
            raise HTTPException(400, "Use at least 6 characters.")
        salt = secrets.token_bytes(16)
        atomic_write(self._pin_file, f"{salt.hex()}:{self._stretch(pin, salt).hex()}", 0o600)

    @staticmethod
    def _stretch(pin: str, salt: bytes) -> bytes:
        return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1)

    def check_pin(self, pin: str, who: str) -> bool:
        now = time.time()
        recent = [t for t in self._tries.get(who, []) if now - t < 300]
        if len(recent) >= 5:
            raise HTTPException(429, "Too many wrong attempts. Please wait five minutes.")
        ok = False
        if self.has_pin:
            salt, _, want = self._pin_file.read_text().partition(":")
            ok = hmac.compare_digest(self._stretch(pin, bytes.fromhex(salt)).hex(), want)
        self._tries[who] = [] if ok else [*recent, now]
        if len(self._tries) > 2000:
            self._tries.clear()
        return ok

    def admin(self, request: Request) -> None:
        """Dependency for every curator route."""
        bearer = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if self.valid_session(request.cookies.get(COOKIE)) or self.valid_key(bearer):
            return
        raise HTTPException(401, "Please sign in.")


# ---------------------------------------------------------------- names of this computer
def addresses() -> list[str]:
    """This computer's addresses on the local network, best guess first."""
    out = []
    for name, addrs in psutil.net_if_addrs().items():
        if name.startswith(("docker", "veth", "br-", "virbr", "lo", "tun", "tap")):
            continue
        for a in addrs:
            if a.family == socket.AF_INET and not a.address.startswith(("127.", "169.254.")):
                out.append(a.address)
    return sorted(out, key=lambda x: (not x.startswith("192.168."), not x.startswith("10."), x))


def good_host(host: str, lan: bool) -> bool:
    """Refuse requests for other names, so that a web page cannot reach the app through a forged address."""
    name = host.rsplit(":", 1)[0].strip("[]").lower() if host.count(":") <= 1 or host.startswith("[") else host.lower()
    if name in ("localhost", "127.0.0.1", "::1"):
        return True
    if not lan:
        return False
    try:
        return ipaddress.ip_address(name).is_private
    except ValueError:
        own = socket.gethostname().lower()
        return name in (own, f"{own}.local", own.split(".")[0], f"{own.split('.')[0]}.local")


def same_origin(origin: str | None, host: str) -> bool:
    if not origin:
        return True  # not a browser, or a plain navigation
    return origin.partition("://")[2].lower() == host.lower()


# ---------------------------------------------------------------- encryption for other devices
def certificate(folder: Path) -> tuple[Path, Path]:
    """A certificate for this computer, made here. Browsers warn once because no authority has signed it."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert_file, key_file = folder / "certificate.pem", folder / "key.pem"
    names = {"localhost", socket.gethostname(), f"{socket.gethostname().split('.')[0]}.local"}
    ips = {"127.0.0.1", *addresses()}
    if cert_file.exists() and key_file.exists():
        try:
            c = x509.load_pem_x509_certificate(cert_file.read_bytes())
            san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            if c.not_valid_after_utc > datetime.now(UTC) + timedelta(days=30) and ips <= {str(i) for i in san.get_values_for_type(x509.IPAddress)}:
                return cert_file, key_file
        except (ValueError, x509.ExtensionNotFound):
            pass
    try:  # the key stays, so that paired devices still know this PC when only its address has changed
        key = serialization.load_pem_private_key(key_file.read_bytes(), None)
    except (OSError, ValueError, TypeError):
        key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "OpenAvatar Studio")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(who).issuer_name(who).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=820))
            .add_extension(x509.SubjectAlternativeName([*(x509.DNSName(n) for n in sorted(names)), *(x509.IPAddress(ipaddress.ip_address(i)) for i in sorted(ips))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True).sign(key, hashes.SHA256()))
    atomic_write(key_file, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()), 0o600)
    atomic_write(cert_file, cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file
