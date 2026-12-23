"""Discover publisher icons without storing images or changing publisher records."""

from codecs import getincrementaldecoder
from concurrent.futures import Future
from dataclasses import dataclass
from enum import StrEnum
from html.parser import HTMLParser
from http.client import HTTPException
from ipaddress import ip_address
import re
import socket
import ssl
from threading import BoundedSemaphore, Thread
from time import monotonic
from urllib.parse import urljoin, urlsplit, urlunsplit
from xml.parsers import expat

import certifi
import idna
import urllib3


MAX_REDIRECTS = 3
MAX_CANDIDATES = 6
MAX_PAGE_BYTES = 512 * 1024
MAX_ICON_BYTES = 256 * 1024
TOTAL_SECONDS = 12
_slots = BoundedSemaphore(8)
_ports = {"https": 443, "http": 80}


class LogoIssue(StrEnum):
    """Fixed, admin-safe descriptions. Never include remote data or exception text."""

    MISSING = "Missing landing URL"
    INVALID = "Invalid landing URL"
    UNSAFE = "Unsafe destination"
    CONNECTION = "Connection failed"
    TLS = "TLS verification or handshake failed"
    HTTP = "HTTP request failed"
    TIMEOUT = "Lookup timed out"
    OVERSIZED = "Response too large"
    NO_ICON = "No usable icon"
    BUSY = "Discovery service busy"
    FAILED = "Discovery failed"


@dataclass(frozen=True)
class LogoResult:
    url: str | None = None
    issue: LogoIssue | None = None


class _FetchError(Exception):
    def __init__(self, issue):
        self.issue = issue
        super().__init__(issue)


def _public(address):
    return (
        address.is_global and not address.is_multicast and not address.is_reserved
        and not address.is_loopback and not address.is_link_local
        and not getattr(address, "is_site_local", False)
        and not getattr(address, "ipv4_mapped", None)
    )


def _destination(url):
    if not url or len(url) > 4096 or re.search(r"[\x00-\x20\x7f\\]", url):
        raise ValueError("Invalid URL")
    parts = urlsplit(url)
    port = _ports.get(parts.scheme)
    host = parts.hostname
    if not port or not host:
        raise ValueError("Invalid URL")
    if ("@" in parts.netloc or "%" in parts.netloc
            or parts.port not in (None, port) or parts.path.startswith("//")):
        raise _FetchError(LogoIssue.UNSAFE)

    try:
        literal = ip_address(host)
    except ValueError:
        host = idna.encode(host, uts46=True, std3_rules=True).decode("ascii").rstrip(".")
        if host.endswith((".localhost", ".local")) or "." not in host:
            raise _FetchError(LogoIssue.UNSAFE)
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addresses = [ip_address(answer[4][0]) for answer in answers]
    else:
        addresses = [literal]

    if not addresses or not all(map(_public, addresses)):
        raise _FetchError(LogoIssue.UNSAFE)
    address = str(min(addresses, key=lambda ip: ip.version))
    authority = f"[{host}]" if ":" in host else host
    return parts._replace(netloc=authority, fragment=""), address, host, port


def _remaining(deadline):
    seconds = deadline - monotonic()
    if seconds <= 0:
        raise TimeoutError
    return seconds


def _read_icon(response, deadline):
    limit = MAX_ICON_BYTES
    # Never inflate compressed data supplied by an untrusted endpoint.
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        return None
    if int(response.headers.get("Content-Length", "0")) > limit:
        raise _FetchError(LogoIssue.OVERSIZED)
    body = bytearray()
    while len(body) <= limit:
        _remaining(deadline)
        chunk = response.read1(min(16384, limit + 1 - len(body)), decode_content=False)
        if not chunk:
            return bytes(body)
        body.extend(chunk)
    raise _FetchError(LogoIssue.OVERSIZED)


def _fetch(url, deadline, requested, *, icon=False):
    """Follow redirects manually, pinning each connection to a checked address."""
    try:
        for hop in range(MAX_REDIRECTS + 1):
            _remaining(deadline)
            try:
                parts, address, host, port = _destination(url)
            except ValueError:
                raise _FetchError(LogoIssue.INVALID) from None
            if parts.geturl() in requested:
                raise _FetchError(LogoIssue.HTTP)
            requested.add(parts.geturl())
            timeout = urllib3.Timeout(total=_remaining(deadline), connect=2, read=3)
            # Direct pools use neither environment proxies nor a cookie jar.
            if parts.scheme == "https":
                pool = urllib3.HTTPSConnectionPool(
                    address, port, server_hostname=host, assert_hostname=host,
                    cert_reqs="CERT_REQUIRED", ca_certs=certifi.where(),
                )
            else:
                pool = urllib3.HTTPConnectionPool(address, port)
            target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
            with pool, pool.urlopen(
                "GET", target, headers={"Host": parts.netloc, "Accept-Encoding": "identity"},
                timeout=timeout, redirect=False, retries=False, preload_content=False,
                decode_content=False,
            ) as response:
                if response.status in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location or hop == MAX_REDIRECTS:
                        raise _FetchError(LogoIssue.HTTP)
                    try:
                        url = urljoin(parts.geturl(), location)
                    except ValueError:
                        raise _FetchError(LogoIssue.INVALID) from None
                    continue
                if not icon:
                    return _read_page(response, parts.geturl(), deadline)
                if response.status != 200:
                    if response.status in (404, 410):
                        raise _FetchError(LogoIssue.NO_ICON)
                    raise _FetchError(LogoIssue.HTTP)
                mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
                body = _read_icon(response, deadline)
                if body:
                    return parts.geturl(), mime, body
                raise _FetchError(LogoIssue.NO_ICON)
    except urllib3.exceptions.NewConnectionError:
        raise _FetchError(LogoIssue.CONNECTION) from None
    except (TimeoutError, urllib3.exceptions.TimeoutError):
        raise _FetchError(LogoIssue.TIMEOUT) from None
    except (ssl.SSLError, urllib3.exceptions.SSLError):
        raise _FetchError(LogoIssue.TLS) from None
    except OSError:
        raise _FetchError(LogoIssue.CONNECTION) from None
    except (ValueError, HTTPException, urllib3.exceptions.HTTPError):
        raise _FetchError(LogoIssue.HTTP) from None


class _Icons(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.icons = {}
        self.head_closed = False

    def handle_endtag(self, tag):
        if tag == "head":
            self.head_closed = True

    def handle_starttag(self, tag, attrs):
        if self.head_closed or tag != "link" or len(self.icons) >= 64:
            return
        attrs = dict(attrs)
        rel = (attrs.get("rel") or "").lower().split()
        apple = "apple-touch-icon" in rel or "apple-touch-icon-precomposed" in rel
        href = (attrs.get("href") or "").strip()
        if not href or not (apple or "icon" in rel):
            return
        try:
            url = urljoin(self.page, href).partition("#")[0]
        except ValueError:
            return
        sizes = (attrs.get("sizes") or "").lower().split()
        # Scalable icons and sufficiently large squares suit high-density displays.
        square = max((int(m[1]) for size in sizes
                      if (m := re.fullmatch(r"([1-9]\d{0,4})x\1", size))), default=0)
        scalable = "any" in sizes or attrs.get("type") == "image/svg+xml"
        if scalable:
            score = 512
        elif sizes:
            score = square or 1
        else:
            score = 180 if apple else 32
        self.icons[url] = max(self.icons.get(url, 0), score)


@dataclass(frozen=True)
class _LandingPage:
    url: str
    icons: dict[str, int]
    issue: LogoIssue | None = None


def _read_page(response, url, deadline):
    # Only an actual response from a validated destination permits fallback.
    if response.status != 200:
        return _LandingPage(url, {}, LogoIssue.HTTP)
    mime = response.headers.get("Content-Type", "").partition(";")[0].strip().lower()
    encoding = response.headers.get("Content-Encoding", "identity").lower()
    if mime not in ("text/html", "application/xhtml+xml") or encoding != "identity":
        return _LandingPage(url, {}, LogoIssue.NO_ICON)

    # Content-Length describes the entire document, not the head we need.
    parser = _Icons(url)
    decoder = getincrementaldecoder("utf-8")(errors="replace")
    remaining = MAX_PAGE_BYTES
    try:
        while remaining and not parser.head_closed:
            _remaining(deadline)
            chunk = response.read1(min(16384, remaining), decode_content=False)
            if not chunk:
                break
            remaining -= len(chunk)
            parser.feed(decoder.decode(chunk))
        parser.close()
    except (ValueError, AssertionError):
        pass  # Keep links found before malformed markup.
    except (HTTPException, urllib3.exceptions.ProtocolError):
        return _LandingPage(url, parser.icons, LogoIssue.HTTP)
    capped = not remaining and not parser.head_closed
    return _LandingPage(url, parser.icons, LogoIssue.OVERSIZED if capped else None)


def _svg(body):
    parser = expat.ParserCreate(namespace_separator=" ")
    root = None

    def start(name, attrs):
        nonlocal root
        if root is None:
            root = name

    def reject_doctype(*args):
        raise ValueError("No document types")

    parser.StartElementHandler = start
    parser.StartDoctypeDeclHandler = reject_doctype
    try:
        parser.Parse(body, True)
    except (ValueError, LookupError, expat.ExpatError):
        return False
    return root in ("svg", "http://www.w3.org/2000/svg svg")


def _ico(body):
    if not body.startswith(b"\x00\x00\x01\x00"):
        return False
    directory_end = 6 + 16 * int.from_bytes(body[4:6], "little")
    if directory_end >= len(body):
        return False
    for entry in range(6, directory_end, 16):
        size = int.from_bytes(body[entry + 8:entry + 12], "little")
        offset = int.from_bytes(body[entry + 12:entry + 16], "little")
        if size >= 12 and directory_end <= offset <= len(body) - size:
            # ICO entries contain either a PNG or a Windows bitmap header.
            if body[offset:offset + 8] == b"\x89PNG\r\n\x1a\n":
                return True
            if int.from_bytes(body[offset:offset + 4], "little") in (12, 40, 52, 56, 108, 124):
                return True
    return False


def _image(mime, body):
    # Check the payload as well as the declared type to reject disguised error pages.
    if mime == "image/png":
        return (body.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
                and b"IDAT" in body and body.endswith(b"IEND\xaeB\x60\x82"))
    if mime in ("image/x-icon", "image/vnd.microsoft.icon", "image/ico", "image/icon"):
        return _ico(body)
    if mime == "image/svg+xml":
        return _svg(body)
    if mime == "image/jpeg":
        return body.startswith(b"\xff\xd8\xff") and body.endswith(b"\xff\xd9")
    if mime == "image/webp":
        return body.startswith(b"RIFF") and body[8:15] == b"WEBPVP8"
    return False


def _discover(landingpage, deadline):
    requested = set()
    page = _fetch(landingpage, deadline, requested)
    fallback = urljoin(page.url, "/favicon.ico")
    urls = sorted(page.icons, key=page.icons.get, reverse=True)[:MAX_CANDIDATES]
    if fallback not in urls and fallback not in requested:
        urls.append(fallback)
    issue = page.issue or LogoIssue.NO_ICON
    fallback_allowed = True
    for url in urls:
        if url in requested or (url == fallback and not fallback_allowed):
            continue
        if monotonic() >= deadline:
            return LogoResult(issue=page.issue or LogoIssue.TIMEOUT)
        try:
            icon = _fetch(url, deadline, requested, icon=True)
        except _FetchError as error:
            if error.issue in (LogoIssue.UNSAFE, LogoIssue.INVALID):
                fallback_allowed = False
            # Keep the first actionable failure even if /favicon.ico is absent.
            if not page.issue and issue == LogoIssue.NO_ICON and error.issue != LogoIssue.INVALID:
                issue = error.issue
            continue
        if _image(icon[1], icon[2]):
            return LogoResult(url=icon[0])
    return LogoResult(issue=issue)


def discover_publisher_logo(landingpage: str | None) -> str | None:
    """Return a verified icon URL, or None. No publisher or file is modified."""
    return discover_publisher_logo_result(landingpage).url


def discover_publisher_logo_result(landingpage: str | None) -> LogoResult:
    """Run one discovery and retain a safe failure reason for the caller."""
    if not isinstance(landingpage, str) or not landingpage.strip():
        return LogoResult(issue=LogoIssue.MISSING)
    # Socket timeouts cannot bound OS DNS resolution or trickled headers. Bound
    # caller wait and outstanding workers even when the resolver is stalled.
    if not _slots.acquire(blocking=False):
        return LogoResult(issue=LogoIssue.BUSY)
    result = Future()
    deadline = monotonic() + TOTAL_SECONDS

    def run():
        try:
            result.set_result(_discover(landingpage.strip(), deadline))
        except Exception as error:
            result.set_exception(error)
        finally:
            _slots.release()

    try:
        Thread(target=run, daemon=True).start()
    except RuntimeError:
        _slots.release()
        return LogoResult(issue=LogoIssue.BUSY)
    try:
        return result.result(timeout=TOTAL_SECONDS)
    except _FetchError as error:
        return LogoResult(issue=error.issue)
    except TimeoutError:
        return LogoResult(issue=LogoIssue.TIMEOUT)
