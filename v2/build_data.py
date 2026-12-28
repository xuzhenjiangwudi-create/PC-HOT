"""Build the V2 news snapshot from the local history without network access."""

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
if __package__:
    from .translate_news import apply_cache
    from .classify import canonical_url, classify, CHIP, ODM, OEM
else:
    from translate_news import apply_cache
    from classify import canonical_url, classify, CHIP, ODM, OEM


V2_DIR = Path(__file__).resolve().parent
HISTORY = V2_DIR.parent / "data" / "news_history.jsonl"
OUTPUT = V2_DIR / "data" / "news.json"
LOCAL_SCRIPT = V2_DIR / "data" / "news.js"

BRAND_ALIASES = {
    "Lenovo": ("lenovo", "联想"), "Intel": ("intel", "英特尔"),
    "AMD": ("amd",), "ASUS": ("asus", "华硕"), "LG": ("lg",),
    "NVIDIA": ("nvidia", "英伟达"), "Dell": ("dell",),
    "Apple": ("apple", "苹果"), "Microsoft": ("microsoft", "微软"),
    "HP": ("hp", "惠普"), "Samsung": ("samsung", "三星"),
    "MSI": ("msi",), "Acer": ("acer",), "Snapdragon": ("snapdragon",),
    "Razer": ("razer",), "Sony": ("sony",), "Qualcomm": ("qualcomm", "高通"),
    "Huawei": ("huawei", "华为"), "Google": ("google", "谷歌"),
    "Windows": ("windows",), "Gigabyte": ("gigabyte",), "Framework": ("framework",),
    "Corsair": ("corsair",), "Xiaomi": ("xiaomi", "小米"),
    "Micron": ("micron", "美光"), "ASRock": ("asrock",), "HONOR": ("honor", "荣耀"),
    "Seagate": ("seagate", "希捷"), "MediaTek": ("mediatek", "联发科"),
    "Crucial": ("crucial",), "SK hynix": ("sk hynix", "海力士"),
    "Logitech": ("logitech",), "Kingston": ("kingston",),
}
BRAND_LOOKUP = {alias.casefold(): name for name, aliases in BRAND_ALIASES.items() for alias in aliases}


def build_snapshot(history_path=HISTORY):
    records = {}
    invalid_lines = []
    excluded = []
    seen = set()
    legacy_cost = 0
    duplicates = 0

    for number, line in enumerate(history_path.read_text(encoding="utf-8-sig").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            if not isinstance(item, dict) or not item.get("link") or not item.get("title"):
                raise ValueError("missing required fields")
            link = canonical_url(item["link"])
            published = datetime.fromisoformat(item["published_at"])
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
        except (ValueError, TypeError, KeyError):
            invalid_lines.append(number)
            continue

        if link in seen:
            duplicates += 1
            continue
        seen.add(link)
        legacy_cost += int(bool(item.get("cost_flag")) or item.get("category") == "成本价格")
        category = classify(item)
        if category is None:
            excluded.append({"line": number, "title": item["title"], "source": item.get("source"), "link": link})
            continue
        title = item["title"] + " " + (item.get("title_en") or "")
        brand = (item.get("brand") or "").strip()
        records[link] = {
            "id": item.get("id"),
            "title": item["title"],
            "title_en": item.get("title_en") or "",
            "summary": item.get("summary") or "",
            "summary_en": item.get("summary_en") or "",
            "link": link,
            "source": item.get("source") or "未知来源",
            "published_at": published.astimezone(timezone.utc).isoformat(),
            "category": category,
            "brand": BRAND_LOOKUP.get(brand.casefold(), brand),
            "cost_signal": category == "成本价格",
            "chip_topic": bool(CHIP.search(title)),
            "oem_topic": bool(ODM.search(title) or OEM.search(title)),
            "confidence": "reported",
        }

    articles = sorted(records.values(), key=lambda item: item["published_at"], reverse=True)
    apply_cache(articles)
    return {
        "schema_version": 2,
        "article_count": len(articles),
        "source_count": len({item["source"] for item in articles}),
        "latest_published_at": articles[0]["published_at"] if articles else None,
        "categories": dict(Counter(item["category"] for item in articles)),
        "quality": {"invalid_lines": invalid_lines, "duplicate_links": duplicates,
                    "legacy_cost": legacy_cost, "excluded_count": len(excluded)},
        "excluded": excluded,
        "articles": articles,
    }


def main():
    snapshot = build_snapshot()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    review = OUTPUT.with_name("review.json")
    review.write_text(json.dumps(snapshot.pop("excluded"), ensure_ascii=False, indent=2), encoding="utf-8")
    write_public(snapshot)


def write_public(snapshot):
    if not snapshot["articles"] or len(snapshot["articles"]) != snapshot["article_count"]:
        raise ValueError("Empty or inconsistent snapshot")
    temporary = OUTPUT.with_suffix(".tmp")
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(OUTPUT)
    temporary = LOCAL_SCRIPT.with_suffix(".tmp")
    temporary.write_text("window.PC_HOT_DATA = " + json.dumps(snapshot, ensure_ascii=True) + ";\n", encoding="utf-8")
    temporary.replace(LOCAL_SCRIPT)
    print(f"V2: {snapshot['article_count']} unique articles, {snapshot['source_count']} sources")
    print(f"Data quality: {snapshot['quality']}")


if __name__ == "__main__":
    main()
