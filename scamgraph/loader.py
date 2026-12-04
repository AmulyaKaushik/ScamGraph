"""Load the world from data/world. The answer key is never read here."""

import json
from pathlib import Path

from scamgraph.config import WORLD_DIR
from scamgraph.models import Evidence, Indicator, PageSnapshot, Registry, World


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def world_exists(world_dir: Path = WORLD_DIR) -> bool:
    return (world_dir / "indicators.json").exists()


def load_world(world_dir: Path = WORLD_DIR) -> World:
    return World(
        indicators=[Indicator(**i) for i in _read(world_dir / "indicators.json")],
        evidence=[Evidence(**e) for e in _read(world_dir / "evidence.json")],
        pages=[PageSnapshot(**p) for p in _read(world_dir / "pages.json")],
        registry=Registry(**_read(world_dir / "registry.json")),
    )
