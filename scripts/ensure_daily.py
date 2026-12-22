"""Collect once per Beijing calendar day, including a weekly fallback."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

from generate_news import data_only_mode

STAMP = Path("data/last-collection.txt")
HISTORY = Path("data/news_history.jsonl")


def ensure_daily():
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    if (HISTORY.is_file() and HISTORY.stat().st_size and STAMP.is_file()
            and STAMP.read_text(encoding="ascii").strip() == today):
        print(f"Collection already completed for {today} (Beijing).")
        return
    if not data_only_mode() or not HISTORY.is_file() or not HISTORY.stat().st_size:
        raise RuntimeError("No usable daily collection. Stop before publishing.")
    STAMP.write_text(today + "\n", encoding="ascii")


if __name__ == "__main__":
    ensure_daily()
