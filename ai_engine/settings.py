import json
from pathlib import Path

SETTINGS = Path.home() / ".dayeaser" / "ai_settings.json"

def get_settings():
    if not SETTINGS.exists():
        return {
            "mode": "cloud",
            "consent": False
        }
    return json.loads(SETTINGS.read_text())

