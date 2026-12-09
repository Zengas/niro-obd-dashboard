"""User settings and data paths (local only)."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

from platformdirs import user_data_path, user_documents_path

from nirodash import APP_NAME

log = logging.getLogger(__name__)


def app_data_dir() -> Path:
    """%LOCALAPPDATA%\\NiroDash - settings and logs."""
    p = user_data_path(APP_NAME, appauthor=False, roaming=False)
    p.mkdir(parents=True, exist_ok=True)
    return p


def default_documents_dir() -> Path:
    return user_documents_path() / APP_NAME


@dataclass
class Settings:
    language: str = "pt_PT"
    theme: str = "dark"
    data_dir: str = ""
    last_adapter_address: str = ""
    last_adapter_name: str = ""
    mask_vin_in_captures: bool = True
    auto_reconnect: bool = True
    poll_fast_s: float = 1.0
    poll_medium_s: float = 8.0
    poll_slow_s: float = 60.0
    sleep_stop_minutes: float = 10.0
    extra: dict = field(default_factory=dict)

    @property
    def documents_dir(self) -> Path:
        p = Path(self.data_dir) if self.data_dir else default_documents_dir()
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def captures_dir(self) -> Path:
        p = self.documents_dir / "captures"
        p.mkdir(parents=True, exist_ok=True)
        return p

    # ------------------------------------------------------------ persistence
    @staticmethod
    def path() -> Path:
        return app_data_dir() / "settings.json"

    @classmethod
    def load(cls) -> Settings:
        p = cls.path()
        if not p.exists():
            return cls()
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            known = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in raw.items() if k in known})
        except (OSError, ValueError, TypeError) as exc:
            log.warning("Could not read settings (%s); using defaults", exc)
            return cls()

    def save(self) -> None:
        try:
            self.path().write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            log.error("Could not save settings: %s", exc)
