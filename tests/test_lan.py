import pytest

from mira import lan


def test_cert_is_created_once_and_fingerprint_is_stable(tmp_path):
    try:
        cert, key = lan.ensure_cert(tmp_path)
    except SystemExit:
        pytest.skip("openssl yok")
    fp = lan.fingerprint(cert)
    assert len(fp) == 64 and fp == fp.upper()
    assert lan.ensure_cert(tmp_path) == (cert, key)
    assert lan.fingerprint(cert) == fp
    assert lan.short_fingerprint(fp) == f"{fp[0:4]} {fp[4:8]} {fp[8:12]} {fp[12:16]}"


def test_lan_ips_skip_loopback_and_link_local():
    assert all(not ip.startswith(("127.", "169.254.")) for ip in lan.lan_ips())


def test_pair_link_round_trips_through_url_encoding():
    from urllib.parse import parse_qs, urlsplit

    link = lan.pair_link("https://192.168.1.5:8766", "a+b/c=d", "AB" * 32)
    parts = urlsplit(link)
    assert (parts.scheme, parts.netloc) == ("mira", "pair")
    assert parse_qs(parts.query) == {"u": ["https://192.168.1.5:8766"], "k": ["a+b/c=d"], "f": ["AB" * 32]}


def test_pair_page_contains_qr_svg():
    page = lan._pair_page(lan.pair_link("https://x:1", "k", "F" * 64), "https://x:1", "FFFF FFFF FFFF FFFF")
    assert "<svg" in page and "FFFF FFFF" in page
