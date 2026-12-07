"""LAC settings: defaults < config file < environment variables.

Config file: $LAC_CONFIG or ~/.config/lac/config.json (JSON object).
Data (audit DB, sessions, backups of changed config) lives outside the source tree:
$LAC_DATA_DIR or ~/.local/share/lac
"""
from __future__ import annotations

import getpass
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

HELPER_PATH = "/usr/local/libexec/lac/lac-helper"


@dataclass
class Settings:
    host: str = "127.0.0.1"
    port: int = 8000
    data_dir: Path = field(default_factory=lambda: Path.home() / ".local/share/lac")
    helper_path: str = HELPER_PATH
    session_hours: int = 12
    terminal_idle_minutes: int = 30
    rollback_seconds: int = 60
    app_user: str = field(default_factory=getpass.getuser)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "lac.db"

    @property
    def state_dir(self) -> Path:
        return self.data_dir / "state"


def load_settings() -> Settings:
    s = Settings()
    cfg_path = Path(os.environ.get("LAC_CONFIG", Path.home() / ".config/lac/config.json"))
    if cfg_path.is_file():
        data = json.loads(cfg_path.read_text())
        if not isinstance(data, dict):
            raise ValueError("config.json must contain a JSON object")
        for k, v in data.items():
            if k in s.__dataclass_fields__:
                setattr(s, k, Path(v) if k == "data_dir" else v)
    env_map = {"LAC_HOST": "host", "LAC_PORT": "port", "LAC_DATA_DIR": "data_dir",
               "LAC_HELPER": "helper_path", "LAC_ROLLBACK_SECONDS": "rollback_seconds"}
    for env, attr in env_map.items():
        if env in os.environ:
            val = os.environ[env]
            if attr == "data_dir":
                val = Path(val)
            elif attr in ("port", "rollback_seconds"):
                val = int(val)
            setattr(s, attr, val)
    s.data_dir = Path(s.data_dir).expanduser()
    s.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    s.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    return s


_settings: Settings | None = None


def settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = load_settings()
    return _settings
