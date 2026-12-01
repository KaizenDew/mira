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


def test_pair_link_carries_remote_address_and_access_token():
    from urllib.parse import parse_qs, urlsplit

    remote = lan.RemoteAccess("https://mira.example.com/", "id.access", "s3cr3t")
    query = parse_qs(urlsplit(lan.pair_link("https://192.168.1.5:8766", "k" * 24, "AB" * 32, remote)).query)
    assert query["r"] == ["https://mira.example.com"]
    assert (query["ci"], query["cs"]) == (["id.access"], ["s3cr3t"])


def _clear_remote_env(monkeypatch):
    for name in ("MIRA_PUBLIC_URL", "CF_ACCESS_CLIENT_ID", "CF_ACCESS_CLIENT_SECRET"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("url", ["", "http://mira.example.com", "https://"])
def test_remote_access_is_off_without_https_url(monkeypatch, url):
    _clear_remote_env(monkeypatch)
    monkeypatch.setenv("MIRA_PUBLIC_URL", url)
    assert lan.RemoteAccess.from_env() is None


def test_remote_access_without_cloudflare_token_sends_only_the_address(monkeypatch):
    from urllib.parse import parse_qs, urlsplit

    _clear_remote_env(monkeypatch)
    monkeypatch.setenv("MIRA_PUBLIC_URL", "https://mira.example.com")
    monkeypatch.setenv("CF_ACCESS_CLIENT_ID", "yalniz-kimlik")  # sırrı yoksa jeton hiç kullanılmaz
    remote = lan.RemoteAccess.from_env()
    assert remote is not None and remote.host == "mira.example.com" and not remote.has_token
    query = parse_qs(urlsplit(lan.pair_link("https://192.168.1.5:8766", "k" * 24, "AB" * 32, remote)).query)
    assert query["r"] == ["https://mira.example.com"] and "ci" not in query and "cs" not in query


def test_remote_access_from_env_with_token(monkeypatch):
    _clear_remote_env(monkeypatch)
    monkeypatch.setenv("MIRA_PUBLIC_URL", "https://mira.example.com")
    monkeypatch.setenv("CF_ACCESS_CLIENT_ID", "id.access")
    monkeypatch.setenv("CF_ACCESS_CLIENT_SECRET", "s3cr3t")
    remote = lan.RemoteAccess.from_env()
    assert remote is not None and remote.has_token


def test_lan_ips_skip_vpn_addresses_and_prefer_home_network(monkeypatch):
    monkeypatch.setattr(lan, "_vpn_ips", lambda: {"172.16.0.2"})
    monkeypatch.setattr(
        lan.socket, "getaddrinfo", lambda *a, **k: [(0, 0, 0, "", (ip, 0)) for ip in ("172.16.0.2", "10.0.0.4", "192.168.1.7")]
    )

    # Varsayılan çıkış adresi bu bilgisayarın gerçek ağından gelmesin (test her ağda aynı sonucu versin)
    def no_route(*a, **k):
        raise OSError("test: ağ yok")

    monkeypatch.setattr(lan.socket, "socket", no_route)
    assert lan.lan_ips()[:2] == ["192.168.1.7", "10.0.0.4"] and "172.16.0.2" not in lan.lan_ips()
