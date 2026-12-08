from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

from mira import secret_store

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)
# Şifreli (dpapi:) anahtarlar ortamda yerinde çözülür: os.getenv kullanan her yer düz değeri görür
secret_store.decrypt_environ()

_env_secured = False


def secure_env_file(path: Path | None = None) -> list[str]:
    """Açılışta bir kez: eski `.env`'deki düz metin anahtarları şifreli yazar (MIRA_ENCRYPT_SECRETS=0 ile kapanır).

    Yalnızca gerçek açılışta çağrılır (sunucu, telefon dinleyicisi, kurulum); modülü içe aktarmak dosyaya dokunmaz.
    """
    global _env_secured
    if path is None:
        if _env_secured:
            return []
        _env_secured = True
        path = PROJECT_ROOT / ".env"
    return secret_store.migrate_env_file(path)


def _as_bool(val: str | None, default: bool = False) -> bool:
    if val is None:
        return default
    return val.strip().lower() in {"1", "true", "yes", "evet", "on"}


@dataclass(frozen=True)
class Settings:
    assistant_name: str
    nvidia_api_key: str
    nvidia_base_url: str
    nvidia_model: str
    nvidia_vision_model: str
    enable_thinking: bool
    tts_voice: str
    tts_rate: str
    gemini_api_key: str
    elevenlabs_api_key: str
    elevenlabs_voice_id: str
    local_tts_url: str
    host: str
    port: int
    data_dir: Path
    default_city: str
    security_mode: str  # balanced | safe_only | autonomous
    spotify_client_id: str = ""
    spotify_redirect_uri: str = "http://127.0.0.1:8765/api/spotify/callback"
    google_client_id: str = ""
    google_client_secret: str = ""
    max_tokens: int = 4096
    max_tool_rounds: int = 8
    persona: str = "normal"  # normal ya da kisilikler/<ad>.toml dosyasının adı

    @property
    def has_api_key(self) -> bool:
        key = self.nvidia_api_key.strip()
        return bool(key) and "BURAYA_ANAHTARINI_YAZ" not in key

    @property
    def db_path(self) -> Path:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return self.data_dir / "memory.db"


def load_settings() -> Settings:
    raw_data_dir = os.getenv("DATA_DIR", "").strip()
    data_dir = Path(raw_data_dir).expanduser().resolve() if raw_data_dir else (PROJECT_ROOT / "data")
    mode = os.getenv("SECURITY_MODE", "balanced").strip().lower()
    if mode not in {"balanced", "safe_only", "autonomous"}:
        mode = "balanced"

    host = os.getenv("HOST", "127.0.0.1").strip()
    port = int(os.getenv("PORT", "8765"))
    default_sp_redirect = f"http://{host}:{port}/api/spotify/callback"

    return Settings(
        assistant_name=os.getenv("ASSISTANT_NAME", "Mira").strip() or "Mira",
        nvidia_api_key=os.getenv("NVIDIA_API_KEY", "").strip(),
        nvidia_base_url=os.getenv("NVIDIA_BASE_URL", "https://integrate.api.nvidia.com/v1").rstrip("/"),
        nvidia_model=os.getenv("NVIDIA_MODEL", "nvidia/nemotron-3-ultra-550b-a55b").strip(),
        nvidia_vision_model=os.getenv("NVIDIA_VISION_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b").strip(),
        enable_thinking=_as_bool(os.getenv("ENABLE_THINKING"), False),
        tts_voice=os.getenv("TTS_VOICE", "tr-TR-EmelNeural").strip(),
        tts_rate=os.getenv("TTS_RATE", "-2%").strip(),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        elevenlabs_api_key=os.getenv("ELEVENLABS_API_KEY", "").strip(),
        elevenlabs_voice_id=os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL").strip(),
        local_tts_url=os.getenv("LOCAL_TTS_URL", "").strip(),
        host=host,
        port=port,
        data_dir=data_dir,
        default_city=os.getenv("DEFAULT_CITY", "Istanbul").strip() or "Istanbul",
        persona=os.getenv("MIRA_PERSONA", "normal").strip().lower() or "normal",
        security_mode=mode,
        spotify_client_id=os.getenv("SPOTIFY_CLIENT_ID", "").strip(),
        google_client_id=os.getenv("GOOGLE_CLIENT_ID", "").strip(),
        google_client_secret=os.getenv("GOOGLE_CLIENT_SECRET", "").strip(),
        spotify_redirect_uri=os.getenv("SPOTIFY_REDIRECT_URI", default_sp_redirect).strip() or default_sp_redirect,
    )
