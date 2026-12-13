"""Settings stored in config.json (git-ignored)."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class Config:
    port: int = 8765
    host: str = "0.0.0.0"
    pin_hash: str = ""
    plugins_dir: str = "plugins"


def load_config(path: Path) -> Config:
    path = Path(path)
    if not path.exists():
        return Config()
    data = json.loads(path.read_text(encoding="utf-8"))
    known = {f.name for f in fields(Config)}
    return Config(**{k: v for k, v in data.items() if k in known})


def save_config(cfg: Config, path: Path) -> None:
    Path(path).write_text(json.dumps(asdict(cfg), indent=2) + "\n", encoding="utf-8")
