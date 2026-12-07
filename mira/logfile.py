"""Sunucu kayıtlarını dosyaya da yazar: data/logs/mira.log.

Pencere kapanınca konsol çıktısı kaybolur; hata bildirirken bu dosya eklenebilir. Dosya en fazla
1 MB olur, eskileri mira.log.1..3 olarak tutulur. Mail, sohbet metni ya da anahtar burada yazmaz:
Mira'nın kayıtları zaten yalnızca olayları ve hata türlerini içerir.
"""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
# Mira'nın kendi kayıtları ve uvicorn'un yakalanmamış hata kayıtları ("Exception in ASGI application")
_LOGGERS = ("mira", "uvicorn.error")


class _MiraFileHandler(RotatingFileHandler):
    """Ayırt etmek için ayrı sınıf: yeniden kurulumda eskisi bulunup kapatılır."""


def setup(data_dir: Path, level: int = logging.INFO) -> Path | None:
    path = Path(data_dir) / "logs" / "mira.log"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = _MiraFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8", delay=True)
    except OSError:
        return None
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler.setLevel(level)
    for name in _LOGGERS:
        logger = logging.getLogger(name)
        for old in [h for h in logger.handlers if isinstance(h, _MiraFileHandler)]:
            logger.removeHandler(old)
            old.close()
        logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > level:
            logger.setLevel(level)
    return path
