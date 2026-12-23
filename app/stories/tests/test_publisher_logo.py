from base64 import b64decode
from io import BytesIO
import socket
import struct
from threading import Event
from unittest.mock import patch

from django.test import SimpleTestCase
import urllib3

from stories.services import publisher_logo as logos


PAGE = "https://news.example/section/index.html"
PUBLIC = "93.184.216.34"
PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUB"
    "AScY42YAAAAASUVORK5CYII="
)
ICO = struct.pack("<HHHBBBBHHII", 0, 1, 1, 1, 1, 0, 0, 1, 32, len(PNG), 22) + PNG
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="5"/></svg>'


def response(body=b"", mime="text/html", status=200, **headers):
    return urllib3.HTTPResponse(
        body=BytesIO(body), status=status, preload_content=False,
        headers={"Content-Type": mime, **headers},
    )


def answers(*ips):
    return [
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))
        for ip in ips
    ]


class PublisherLogoTests(SimpleTestCase):
    def setUp(self):
        # Exercise real pool construction and streamed response reads, never sockets.
        dns = patch("socket.getaddrinfo", return_value=answers(PUBLIC))
        http = patch.object(urllib3.HTTPConnectionPool, "urlopen", autospec=True)
        self.dns = dns.start()
        self.http = http.start()
        self.addCleanup(dns.stop)
        self.addCleanup(http.stop)

    def discover(self, *responses, page=PAGE):
        self.http.side_effect = responses
        return logos.discover_publisher_logo(page)

    def test_relative_square_icon_beats_smaller_and_rectangular_icons(self):
        page = response(b"""
            <link rel="shortcut icon" sizes="16x16" href="small.png">
            <link rel="icon" sizes="600x90" href="banner.png">
            <link rel="APPLE-TOUCH-ICON" sizes="128x128 180x180" href="../touch.png?v=2&amp;a=b">
        """)
        self.assertEqual(
            self.discover(page, response(PNG, "image/png")),
            "https://news.example/touch.png?v=2&a=b",
        )
        self.assertEqual(self.http.call_count, 2)

    def test_safe_landing_page_diagnostics(self):
        issue = logos.LogoIssue
        for failure, expected in [
            (urllib3.exceptions.NewConnectionError(None, "private details"), issue.CONNECTION),
            (urllib3.exceptions.SSLError("private details"), issue.TLS),
            (urllib3.exceptions.ReadTimeoutError(None, PAGE, "private details"), issue.TIMEOUT),
            (response(status=302, Location="http://127.0.0.1/"), issue.UNSAFE),
        ]:
            with self.subTest(expected=expected):
                self.http.reset_mock()
                self.http.side_effect = [failure]
                result = logos.discover_publisher_logo_result(PAGE)
                self.assertEqual(result, logos.LogoResult(issue=expected))
                self.http.assert_called_once()
        self.assertEqual(logos.discover_publisher_logo_result("").issue, issue.MISSING)
        self.assertEqual(logos.discover_publisher_logo_result("invalid").issue, issue.INVALID)

    def test_failed_icon_reason_survives_missing_fallback(self):
        for icon, expected in [
            (response(b"<html/>", "image/png"), logos.LogoIssue.NO_ICON),
            (response(status=503), logos.LogoIssue.HTTP),
            (response(PNG, "image/png", **{"Content-Length": "999999"}), logos.LogoIssue.OVERSIZED),
            (TimeoutError(), logos.LogoIssue.TIMEOUT),
        ]:
            with self.subTest(expected=expected):
                self.http.reset_mock()
                self.http.side_effect = [
                    response(b'<link rel="icon" href="/icon">'), icon, response(status=404),
                ]
                result = logos.discover_publisher_logo_result(PAGE)
                self.assertEqual(result.issue, expected)
                self.assertEqual(self.http.call_count, 3)

    def test_page_and_icon_redirects_and_absolute_url(self):
        result = self.discover(
            response(status=301, Location="https://publisher.example/latest/"),
            response(b'<link rel="shortcut icon" href="https://cdn.example/icon">'),
            response(status=302, Location="/logo.svg"),
            response(SVG, "image/svg+xml; charset=utf-8"),
        )
        self.assertEqual(result, "https://cdn.example/logo.svg")
        self.assertEqual(self.http.call_args.kwargs["headers"]["Host"], "cdn.example")

    def test_relative_link_resolves_against_final_page(self):
        result = self.discover(
            response(status=302, Location="//other.example/releases/"),
            response(b'<link rel=icon href=brand.png>'),
            response(PNG, "image/png"),
        )
        self.assertEqual(result, "https://other.example/releases/brand.png")

    def test_fallback_uses_final_origin_after_invalid_candidates(self):
        result = self.discover(
            response(status=302, Location="http://publisher.example/index"),
            response(b'<link rel=icon href=/a><link rel=icon href=/b><link rel=icon href=/c>'),
            response(b"<html>error</html>", "image/png"),
            response(b"<html/>", "image/svg+xml"),
            response(PNG, "text/html"),
            response(ICO, "image/vnd.microsoft.icon"),
        )
        self.assertEqual(result, "http://publisher.example/favicon.ico")

    def test_missing_and_unsuccessful_icons(self):
        for icon in (response(status=404), response(PNG, "image/png", 403),
                     response(PNG[:-4], "image/png"), response(ICO[:-4], "image/x-icon"),
                     response(b"", "image/png"), response(b"not an icon", "image/x-icon")):
            with self.subTest(icon=icon):
                self.assertIsNone(self.discover(response(b"<html/>"), icon))

    def test_blocks_private_literals_and_invalid_authorities_before_http(self):
        for url in (None, "", "/local", "file:///etc/hosts", "ftp://example.com",
                    "https://user:password@example.com", "http://example.com:8080",
                    "https://example.com:80", "http://localhost", "http://127.0.0.1",
                    "http://169.254.169.254", "https://10.0.0.1", "http://192.0.2.1",
                    "http://224.0.0.1", "http://[::1]", "http://[::ffff:127.0.0.1]",
                    "http://[fe80::1]", "http://[fc00::1]", "http://[2001:db8::1]",
                    "http://[64:ff9b::7f00:1]", "http://[::", "https://evil.example\\@host"):
            with self.subTest(url=url):
                self.assertIsNone(logos.discover_publisher_logo(url))
        self.http.assert_not_called()

    def test_rejects_mixed_dns_and_legacy_numeric_loopback(self):
        for ip in ("10.0.0.5", "::1", "fd00::2", "169.254.1.2", "100.64.0.1"):
            self.dns.return_value = answers(PUBLIC, ip)
            self.assertIsNone(logos.discover_publisher_logo(PAGE))
        self.dns.return_value = answers("127.0.0.1")
        self.assertIsNone(logos.discover_publisher_logo("http://127.1"))
        self.http.assert_not_called()

    def test_checks_every_redirect_and_candidate(self):
        self.assertIsNone(self.discover(response(status=302, Location="http://[::1]/")))
        self.http.reset_mock()
        self.dns.side_effect = [answers(PUBLIC), answers("192.168.1.1"), answers(PUBLIC)]
        result = self.discover(
            response(b'<link rel=icon href="//blocked.example/icon"><link rel=icon href="/next">'),
            response(status=302, Location="http://127.0.0.1/admin"),
        )
        self.assertIsNone(result)
        self.assertEqual([c.args[2] for c in self.http.call_args_list], ["/section/index.html", "/next"])

    def test_pins_ip_and_keeps_tls_hostname_without_credentials(self):
        self.dns.side_effect = [answers(PUBLIC), answers("127.0.0.1")]
        self.assertIsNone(self.discover(response(b"<html/>")))
        self.http.assert_called_once()
        pool, method, path = self.http.call_args.args
        self.assertEqual(pool.host, PUBLIC)
        self.assertEqual(pool.assert_hostname, "news.example")
        self.assertEqual(pool.conn_kw["server_hostname"], "news.example")
        self.assertEqual(pool.cert_reqs, "CERT_REQUIRED")
        kwargs = self.http.call_args.kwargs
        self.assertEqual(kwargs["headers"], {"Host": "news.example", "Accept-Encoding": "identity"})
        self.assertFalse(kwargs["redirect"])
        self.assertFalse(kwargs["retries"])
        self.assertFalse(kwargs["preload_content"])
        self.assertLessEqual(kwargs["timeout"].read_timeout, 3)

    def test_timeout_dns_failure_and_candidate_recovery(self):
        self.assertIsNone(self.discover(urllib3.exceptions.ReadTimeoutError(None, PAGE, "slow")))
        result = self.discover(
            response(b'<link rel=icon href=/slow>'), TimeoutError(), response(ICO, "image/x-icon"),
        )
        self.assertEqual(result, "https://news.example/favicon.ico")
        self.dns.side_effect = socket.gaierror("unavailable")
        self.assertIsNone(logos.discover_publisher_logo(PAGE))

    def test_public_ipv6_and_no_cookie_replay(self):
        result = self.discover(
            response(b"<html/>", **{"Set-Cookie": "test=ignored"}),
            response(PNG, "image/png"),
            page="https://[2606:4700:4700::1111]/home",
        )
        self.assertEqual(result, "https://[2606:4700:4700::1111]/favicon.ico")
        self.dns.assert_not_called()
        self.assertEqual(self.http.call_args.args[0].host, "2606:4700:4700::1111")
        self.assertEqual(self.http.call_args.kwargs["headers"], {
            "Host": "[2606:4700:4700::1111]", "Accept-Encoding": "identity",
        })

    def test_slow_stream_is_closed_when_deadline_passes(self):
        page = response(b"<html/>")
        with patch.object(logos, "monotonic", side_effect=[0, 0, 0, 0, 20]):
            self.assertIsNone(self.discover(page))
        self.assertTrue(page.closed)
        self.http.assert_called_once()

    def test_stalled_dns_cannot_block_caller_indefinitely(self):
        release = Event()
        def stalled(*args, **kwargs):
            release.wait(2)
            return []

        self.dns.side_effect = stalled
        try:
            with patch.object(logos, "TOTAL_SECONDS", 0.05):
                self.assertIsNone(logos.discover_publisher_logo(PAGE))
                self.http.assert_not_called()
        finally:
            release.set()

    def test_redirect_and_candidate_limits(self):
        redirects = [response(status=307, Location=f"/hop{n}") for n in range(logos.MAX_REDIRECTS + 1)]
        self.assertIsNone(self.discover(*redirects))
        self.assertEqual(self.http.call_count, logos.MAX_REDIRECTS + 1)
        self.http.reset_mock()
        html = "".join(f"<link rel=icon href='/{n}'>" for n in range(100))
        failures = [response(status=404) for _ in range(logos.MAX_CANDIDATES)]
        self.assertIsNone(self.discover(response(html.encode()), *failures, response(status=404)))
        self.assertEqual(self.http.call_count, logos.MAX_CANDIDATES + 2)
        self.assertEqual(self.http.call_args.args[2], "/favicon.ico")

    def test_large_content_length_stops_at_head_and_ignores_body_icons(self):
        content = (b'<head><link rel=icon href="first.png"></head>'
                   b'<link rel=icon sizes=any href="/body.svg">' + b"x" * logos.MAX_PAGE_BYTES)
        page = response(content, **{"Content-Length": str(len(content))})
        result = self.discover(page, response(PNG, "image/png"))
        self.assertEqual(result, "https://news.example/section/first.png")
        self.assertLess(page.tell(), logos.MAX_PAGE_BYTES)
        self.assertTrue(page.closed)
        self.assertEqual(self.http.call_count, 2)

    def test_capped_html_without_head_keeps_early_links_only(self):
        page = response(b'<link rel=icon href="/early.png">' + b"x" * logos.MAX_PAGE_BYTES
                        + b'<link rel=icon sizes=any href="/late.svg">')
        result = self.discover(page, response(PNG, "image/png"))
        self.assertEqual(result, "https://news.example/early.png")
        self.assertEqual(page.tell(), logos.MAX_PAGE_BYTES)

    def test_landing_failure_tries_only_final_origin_favicon(self):
        for page in (
            response(status=403), response(status=503), response(b"{}", "application/json"),
            response(b"x" * (logos.MAX_PAGE_BYTES + 1)),
        ):
            with self.subTest(page=page):
                self.http.reset_mock()
                result = self.discover(
                    response(status=301, Location="https://other.example/latest/"),
                    page, response(ICO, "image/x-icon"),
                )
                self.assertEqual(result, "https://other.example/favicon.ico")
                self.assertEqual([c.args[2] for c in self.http.call_args_list],
                                 ["/section/index.html", "/latest/", "/favicon.ico"])
                self.assertEqual(self.http.call_args.kwargs["headers"]["Host"], "other.example")

    def test_failed_fallback_preserves_landing_diagnostics(self):
        for page, reason in (
            (response(status=403), logos.LogoIssue.HTTP),
            (response(b"not html", "text/plain"), logos.LogoIssue.NO_ICON),
            (response(b"x" * (logos.MAX_PAGE_BYTES + 1)), logos.LogoIssue.OVERSIZED),
            (response(b"compressed", **{"Content-Encoding": "gzip"}), logos.LogoIssue.NO_ICON),
        ):
            with self.subTest(reason=reason):
                self.http.reset_mock()
                self.http.side_effect = [page, response(status=500)]
                self.assertEqual(logos.discover_publisher_logo_result(PAGE).issue, reason)
                self.assertEqual(self.http.call_count, 2)

    def test_no_fallback_for_invalid_or_unsafe_redirect(self):
        for target in ("http://[::1]/", "https://user:secret@news.example/", "https://bad.example:abc/"):
            with self.subTest(target=target):
                self.http.reset_mock()
                self.assertIsNone(self.discover(response(status=302, Location=target)))
                self.http.assert_called_once()

    def test_fallback_redirect_cannot_retry_blocked_page(self):
        self.assertIsNone(self.discover(response(status=403), response(status=302, Location=PAGE)))
        self.assertEqual(self.http.call_count, 2)

    def test_expired_deadline_does_not_start_fallback(self):
        with patch.object(logos, "monotonic", side_effect=[0, 0, 0, 13]):
            self.assertIsNone(self.discover(response(status=403)))
        self.http.assert_called_once()

    def test_image_size_limits_are_strict_even_for_valid_prefix(self):
        oversized = PNG + b"x" * logos.MAX_ICON_BYTES
        for icon in (response(PNG, "image/png", **{"Content-Length": str(len(oversized))}),
                     response(oversized, "image/png")):
            with self.subTest(icon=icon):
                self.http.side_effect = [response(b"<head></head>"), icon]
                self.assertEqual(logos.discover_publisher_logo_result(PAGE).issue, logos.LogoIssue.OVERSIZED)
                self.assertTrue(icon.closed)
