"""Offline rehearsal. Work on copies, never change the production V1 files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PREVIEW = ROOT / ".local-weekly"


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "smtplib.send"}:
        raise RuntimeError("Network disabled in local rehearsal")


def main():
    sys.addaudithook(offline)
    import generate_news
    generate_news.USE_OLLAMA = False
    print("本地模拟：仅使用已有历史数据，跳过 AI、实时股价和邮件。", flush=True)
    PREVIEW.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PREVIEW) as tmp:
        stage = Path(tmp)
        (stage / "data").mkdir()
        history = Path("data/news_history.jsonl")
        shutil.copyfile(ROOT / history, stage / history)
        previous = Path.cwd()
        try:
            os.chdir(stage)
            count = generate_news.weekly_build_mode(notify=False, live_quotes=False)
        finally:
            os.chdir(previous)
        if not count or not (stage / "index.html").stat().st_size:
            raise RuntimeError("No weekly news. Previous preview retained.")

        # Use the same post-build history that the scheduled job will see.
        target = stage / "v2"
        target.mkdir()
        for name in ("build_data.py", "classify.py", "translate_news.py"):
            shutil.copyfile(ROOT / "v2" / name, target / name)
        cache = ROOT / "v2/data/translations.json"
        if cache.exists():
            (target / "data").mkdir()
            shutil.copyfile(cache, target / "data" / cache.name)
        sys.stdout.flush()
        subprocess.run([sys.executable, "-B", "-X", "utf8", str(target / "build_data.py")],
                       cwd=stage, check=True)
        data = target / "data"
        snapshot = json.loads((data / "news.json").read_text(encoding="utf-8"))
        script = (data / "news.js").read_text(encoding="utf-8").strip()
        if not snapshot["articles"] or snapshot != json.loads(
                script.removeprefix("window.PC_HOT_DATA = ").removesuffix(";")):
            raise RuntimeError("Empty or inconsistent V2 snapshot")
        (ROOT / "v2/data").mkdir(exist_ok=True)
        for name in ("review.json", "news.json", "news.js"):
            (data / name).replace(ROOT / "v2/data" / name)
        (stage / "index.html").replace(PREVIEW / "index.html")
        print(f"V1: {count} articles -> {PREVIEW / 'index.html'}")
        print(f"V2: {snapshot['latest_published_at']} -> {ROOT / 'v2/index.html'}")
        print("LOCAL ONLY: no email, commit or push.")


if __name__ == "__main__":
    main()
