"""All network access goes through here, so tests can replace `request`."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import socket
import ssl
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from .errors import SourceError

USER_AGENT = "jobkit/1.0 (personal job search tool)"
_SYSTEM_CA_FILES = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt",
                    "/etc/pki/tls/certs/ca-bundle.crt")


def tls_context() -> ssl.SSLContext:
    """Verified TLS, falling back to the system bundle when Python has no certificates."""
    context = ssl.create_default_context()
    if not context.get_ca_certs():
        for path in _SYSTEM_CA_FILES:
            if os.path.exists(path):
                context.load_verify_locations(path)
                break
    return context


_FAKE_IP = ipaddress.ip_network("198.18.0.0/15")

# While set, only hosts this predicate accepts are fetched, also after redirects (see only_hosts).
_HOST_GUARD = None


@contextlib.contextmanager
def only_hosts(allowed, label: str = "allowed hosts"):
    """Inside this block every request, and every redirect, must go to a host `allowed(host)` accepts.
    `./jk discover` uses it so a link in a search result or job ad cannot make it call any other address."""
    global _HOST_GUARD
    previous = _HOST_GUARD
    _HOST_GUARD = (allowed, label)
    try:
        yield
    finally:
        _HOST_GUARD = previous


def _guard(url: str, parts, host: str) -> None:
    if _HOST_GUARD is None:
        return
    allowed, label = _HOST_GUARD
    # user names, odd ports and backslashes can make a client connect somewhere other than `host`
    if "@" in parts.netloc or "\\" in str(url) or parts.port not in (None, 443, 80) or not allowed(host):
        raise SourceError(f"refused: {host or url} is not one of the {label}")


def check_url(url: str) -> None:
    """Links come from job ads and pages: only public http(s) addresses are fetched, never
    file://, ftp:// or the user's own machine and network (JOBKIT_ALLOW_PRIVATE_URLS=1 to allow those)."""
    parts = urlsplit(str(url or ""))
    if parts.scheme.lower() not in ("http", "https"):
        raise SourceError(f"refused: only http and https links are fetched ({url})")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise SourceError(f"refused: no host in {url}")
    try:
        _guard(url, parts, host)
    except ValueError:                        # a port that is not a number
        raise SourceError(f"refused: bad address {url}")
    if os.environ.get("JOBKIT_ALLOW_PRIVATE_URLS") == "1":
        return
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise SourceError(f"refused: {host} is on this machine or network")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except (socket.gaierror, UnicodeError, OSError):
        return                                # unresolvable: the request itself will fail
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip in _FAKE_IP:                    # proxies in fake-ip mode answer every name from this range
            continue
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast \
                or ip.is_unspecified:
            raise SourceError(f"refused: {host} resolves to a private address ({ip})")


class _CheckedRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(req, timeout):
    """One HTTP(S) attempt; every redirect is checked like the first link."""
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()), _CheckedRedirect)
    return opener.open(req, timeout=timeout)


def request(url: str, *, method: str = "GET", data: bytes | None = None,
            headers: dict | None = None, timeout: int = 20, retries: int = 2) -> bytes:
    check_url(url)
    head = {"User-Agent": USER_AGENT, "Accept": "application/json, text/html, */*"}
    head.update(headers or {})
    last = None
    for attempt in range(retries + 1):
        wait = 1.5 * (attempt + 1)
        try:
            req = urllib.request.Request(url, data=data, headers=head, method=method)
            with _open(req, timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                raise SourceError(f"HTTP {exc.code} for {url}", status=exc.code)
            last = SourceError(f"HTTP {exc.code} for {url}", status=exc.code)
            if exc.code == 429:   # rate limited: honour Retry-After, else back off for longer
                wait = max(5.0 * (attempt + 1), _retry_after(exc.headers.get("Retry-After") if exc.headers else None))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            last = SourceError(f"{exc} for {url}")
        if attempt < retries:
            time.sleep(min(wait, MAX_BACKOFF))
    raise last


MAX_BACKOFF = 30.0


def _retry_after(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def get_text(url: str, **kwargs) -> str:
    return request(url, **kwargs).decode("utf-8", "replace")


def get_json(url: str, **kwargs):
    try:
        return json.loads(get_text(url, **kwargs))
    except json.JSONDecodeError as exc:
        raise SourceError(f"not JSON: {url} ({exc})")


def post_json(url: str, payload, *, headers: dict | None = None, **kwargs):
    head = {"Content-Type": "application/json"}
    head.update(headers or {})
    try:
        return json.loads(request(url, method="POST", data=json.dumps(payload).encode(), headers=head, **kwargs))
    except json.JSONDecodeError as exc:
        raise SourceError(f"not JSON: {url} ({exc})")
