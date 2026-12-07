"""Evin dışından tarayıcıyla giriş: Mira'nın kendi şifresi ve oturum çerezi.

Telefon uygulaması erişim anahtarıyla (Authorization: Bearer) bağlanır. Tarayıcı ise
`/login` sayfasında şifreyle giriş yapar ve imzalı bir oturum çerezi alır.

- Şifre düz metin olarak saklanmaz: data/web_login.json içinde yalnızca scrypt özeti durur.
  Şifreyi belirlemek için bilgisayarda: `.venv\\Scripts\\python.exe -m mira.web_login`
- Oturum çerezi = bitiş zamanı + rastgele değer + HMAC imzası. İmza anahtarı da aynı dosyadadır;
  şifre değişince anahtar yenilenir ve bütün eski oturumlar geçersiz olur. Çıkış yapılan oturum
  sunucuda da iptal listesine girer (süresi dolana kadar).
- Çerez HttpOnly, Secure ve SameSite=Strict: sayfadaki betikler okuyamaz, başka bir site
  isteğe ekletemez.
- Kaba kuvvete karşı: aynı adresten 15 dakikada 5, toplamda saatte 20 hatalı denemeden sonra
  giriş bir süre kapanır.
"""

from __future__ import annotations

import base64
import getpass
import hashlib
import hmac
import json
import os
import secrets
import sys
import threading
import time
from collections import deque
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

COOKIE_NAME = "mira_session"
SESSION_SECONDS = 30 * 24 * 3600
MIN_PASSWORD_LENGTH = 12
_SCRYPT = {"n": 2**15, "r": 8, "p": 1}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hash(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, maxmem=2**26, dklen=32)


class Throttle:
    """Hatalı giriş sayacı: adres başına ve toplamda."""

    def __init__(self, per_key: int = 5, per_key_window: float = 900, total: int = 20, total_window: float = 3600) -> None:
        self.per_key, self.per_key_window = per_key, per_key_window
        self.total, self.total_window = total, total_window
        self._by_key: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._lock = threading.Lock()

    @staticmethod
    def _trim(q: deque[float], window: float, now: float) -> None:
        while q and now - q[0] > window:
            q.popleft()

    def allowed(self, key: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        with self._lock:
            q = self._by_key.get(key, deque())
            self._trim(q, self.per_key_window, now)
            self._trim(self._all, self.total_window, now)
            return len(q) < self.per_key and len(self._all) < self.total

    def failed(self, key: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        with self._lock:
            self._by_key.setdefault(key, deque()).append(now)
            self._all.append(now)

    def succeeded(self, key: str) -> None:
        with self._lock:
            self._by_key.pop(key, None)


class WebLogin:
    def __init__(self, data_dir: Path) -> None:
        self.path = Path(data_dir) / "web_login.json"
        self.throttle = Throttle()
        self._state: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        try:
            self._state = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._state = {}

    @property
    def enabled(self) -> bool:
        return bool(self._state.get("hash") and self._state.get("secret"))

    def set_password(self, password: str) -> None:
        if len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Şifre en az {MIN_PASSWORD_LENGTH} karakter olmalı.")
        salt = secrets.token_bytes(16)
        state = {
            "salt": _b64(salt),
            "hash": _b64(_hash(password, salt, **_SCRYPT)),
            **_SCRYPT,
            # Yeni imza anahtarı: eski oturumların hepsi düşer
            "secret": _b64(secrets.token_bytes(32)),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, self.path)
        self._state = state

    def check_password(self, password: str) -> bool:
        if not self.enabled:
            return False
        s = self._state
        expected = _unb64(s["hash"])
        actual = _hash(password, _unb64(s["salt"]), int(s["n"]), int(s["r"]), int(s["p"]))
        return hmac.compare_digest(actual, expected)

    def _sign(self, payload: str) -> str:
        return _b64(hmac.new(_unb64(self._state["secret"]), payload.encode("ascii"), hashlib.sha256).digest())

    def issue(self, now: float | None = None) -> str:
        expires = int((time.time() if now is None else now) + SESSION_SECONDS)
        payload = f"{expires}.{_b64(secrets.token_bytes(12))}"
        return f"{payload}.{self._sign(payload)}"

    def valid(self, token: str, now: float | None = None) -> bool:
        if not self.enabled or not token:
            return False
        try:
            expires, nonce, sig = token.split(".")
            payload = f"{expires}.{nonce}"
            if not hmac.compare_digest(sig, self._sign(payload)):
                return False
            if nonce in self._state.get("revoked", {}):
                return False
            return int(expires) > (time.time() if now is None else now)
        except (ValueError, KeyError):
            return False

    def revoke(self, token: str) -> None:
        """Çıkışta oturumu sunucuda da kapat: çerez bir yerde kopyalanmış olsa bile artık açmaz."""
        if not self.valid(token):
            return
        expires, nonce, _ = token.split(".")
        now = time.time()
        revoked = {n: e for n, e in self._state.get("revoked", {}).items() if e > now}  # süresi dolanlar atılır
        revoked[nonce] = int(expires)
        state = {**self._state, "revoked": revoked}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state), encoding="utf-8")
        os.replace(tmp, self.path)
        self._state = state

    @staticmethod
    def request_token(scope: dict[str, Any]) -> str:
        raw = dict(scope.get("headers") or []).get(b"cookie", b"").decode("latin-1")
        if not raw:
            return ""
        jar = SimpleCookie()
        try:
            jar.load(raw)
        except Exception:
            return ""
        morsel = jar.get(COOKIE_NAME)
        return morsel.value if morsel else ""

    def valid_request(self, scope: dict[str, Any]) -> bool:
        return self.enabled and self.valid(self.request_token(scope))


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def client_key(scope: dict[str, Any]) -> str:
    """Deneme sayacı için adres.

    Tünel (cloudflared) bu bilgisayarda çalışır ve Mira'ya 127.0.0.1'den bağlanır; gerçek istemciyi
    cf-connecting-ip'ye yazar. Bu başlığa yalnızca o durumda güvenilir: Wi-Fi'deki bir cihaz başlığı
    her denemede değiştirerek adres başına sınırı aşamasın.
    """
    client = scope.get("client")
    peer = client[0] if client else "?"
    if peer in _LOOPBACK:
        cf = dict(scope.get("headers") or []).get(b"cf-connecting-ip", b"").decode("latin-1").strip()
        if cf:
            return cf
    return peer


def main() -> None:
    from mira.config import load_settings

    login = WebLogin(load_settings().data_dir)
    print("Mira tarayıcı girişi için şifre belirle (evin dışından mira adresine girerken sorulur).")
    print(f"En az {MIN_PASSWORD_LENGTH} karakter. Yazarken ekranda görünmez.")
    first = getpass.getpass("Yeni şifre: ")
    if first != getpass.getpass("Tekrar: "):
        sys.exit("Şifreler aynı değil; hiçbir şey değişmedi.")
    try:
        login.set_password(first)
    except ValueError as e:
        sys.exit(str(e))
    print(f"Şifre kaydedildi ({login.path}). Açık oturumlar kapatıldı. Mira'yı yeniden başlat.")


if __name__ == "__main__":
    main()
