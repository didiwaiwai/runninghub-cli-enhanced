"""Load and query the capabilities.json endpoint catalog."""
import json
from pathlib import Path

_catalog = None


def load_catalog():
    global _catalog
    if _catalog is None:
        catalog_path = Path(__file__).parent.parent / "data" / "capabilities.json"
        with open(catalog_path, encoding="utf-8") as f:
            raw = json.load(f)
        # capabilities.json has {"endpoints": [...], "total": N, "version": "..."}
        _catalog = raw.get("endpoints", raw) if isinstance(raw, dict) else raw
    return _catalog
