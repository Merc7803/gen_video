from __future__ import annotations

import socket
import unittest

from crawling_agent.ingestion.url_safety import UnsafeUrlError, validate_fetch_url


def resolver_for(*addresses: str):
    def resolve(host: str, port: int):
        return [
            (
                socket.AF_INET6 if ":" in address else socket.AF_INET,
                socket.SOCK_STREAM,
                0,
                "",
                (address, port),
            )
            for address in addresses
        ]

    return resolve


class UrlSafetyTests(unittest.TestCase):
    def test_accepts_https_public_domain_when_all_resolved_ips_are_public(self) -> None:
        validate_fetch_url(
            "https://example.com/feed.xml",
            resolver=resolver_for("93.184.216.34"),
        )

    def test_rejects_userinfo_in_url(self) -> None:
        with self.assertRaises(UnsafeUrlError):
            validate_fetch_url(
                "https://user:password@example.com/feed.xml",
                resolver=resolver_for("93.184.216.34"),
            )

    def test_rejects_localhost_and_internal_ip_literals(self) -> None:
        for url in (
            "https://localhost/feed.xml",
            "https://127.0.0.1/feed.xml",
            "https://10.0.0.1/feed.xml",
            "https://169.254.169.254/latest/meta-data/",
            "https://[::1]/feed.xml",
        ):
            with self.subTest(url=url), self.assertRaises(UnsafeUrlError):
                validate_fetch_url(url, resolver=resolver_for("93.184.216.34"))

    def test_rejects_domain_if_any_resolved_ip_is_internal(self) -> None:
        with self.assertRaises(UnsafeUrlError):
            validate_fetch_url(
                "https://feed.example.com/rss.xml",
                resolver=resolver_for("93.184.216.34", "10.0.0.2"),
            )

    def test_fails_closed_when_dns_resolution_fails(self) -> None:
        def failing_resolver(host: str, port: int):
            raise OSError("dns unavailable")

        with self.assertRaises(UnsafeUrlError):
            validate_fetch_url("https://example.com/feed.xml", resolver=failing_resolver)


if __name__ == "__main__":
    unittest.main()
