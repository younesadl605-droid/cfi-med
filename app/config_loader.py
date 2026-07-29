from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
MODELES_DIR = ROOT / "modeles"
GENERATED_DIR = ROOT / "generated"

GENERATED_DIR.mkdir(parents=True, exist_ok=True)
MODELES_DIR.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=16)
def load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    if not path.suffix:
        path = path.with_suffix(".yaml")
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def cfi_config() -> dict[str, Any]:
    return load_yaml("cfi")


def smic_config() -> dict[str, Any]:
    return load_yaml("smic")


def codes_config() -> dict[str, Any]:
    return load_yaml("codes")
