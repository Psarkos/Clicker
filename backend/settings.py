import os
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path(os.environ.get("CLICKER_DATABASE", ROOT / "clicker.sqlite3"))
COOKIE_SECURE = os.environ.get("CLICKER_COOKIE_SECURE") == "1"
MAX_REQUEST_BYTES = 4096
