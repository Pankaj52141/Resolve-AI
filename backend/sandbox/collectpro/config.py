import json
import os
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent


def load_settings() -> dict:
    path = os.environ.get("COLLECTPRO_SETTINGS", str(_ROOT / "config" / "settings.json"))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)
