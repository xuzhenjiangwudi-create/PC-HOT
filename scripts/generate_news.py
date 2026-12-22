#!/usr/bin/env python3
"""
PC HOT - 聚焦 PC 行业 + 成本优先版
重点关注：PC 硬件、价格、内存/显卡成本、供应链、出货量
支持本地 Ollama Qwen 生成推荐理由
"""

import feedparser
import requests
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
import html
import json
import hashlib
import argparse
from collections import defaultdict

# ==================== 配置 ====================
USE_OLLAMA = True
OLLAMA_URL = "http://localhost:11434/api/generate"
MODEL_NAME = "qwen2.5:7b"
MAX_ENHANCE = 15

RSS_SOURCES = [
    ("IT之家", "https://www.ithome.com/rss/"),
    ("HotHardware", "https://hothardware.com/rss"),
    ("Tom's Hardware", "https://www.tomshardware.com/feeds/all"),
    ("TechSpot", "https://www.techspot.com/backend.xml"),
    ("PC Perspective", "https://pcper.com/feed/"),
    ("PCWorld", "https://www.pcworld.com/feed"),
    ("PC Gamer", "https://www.pcgamer.com/feeds/tag/hardware"),
    ("Digital Trends", "https://www.digitaltrends.com/computing/feed/"),
    ("Tom's Guide", "https://www.tomsguide.com/feeds/all"),
    ("ZDNET", "https://www.zdnet.com/news/rss.xml"),
    ("Windows Central", "https://www.windowscentral.com/feeds.xml"),
    ("TechPowerUp", "https://www.techpowerup.com/rss/news"),
    ("Notebookcheck", "https://www.notebookcheck.net/RSS-Feed-All-Articles-EN.165552.0.html"),
    ("Laptop Mag", "https://www.laptopmag.com/feeds/all"),
]

# 成本/价格相关关键词（高权重）
COST_KEYWORDS = [
    "price", "pricing", "cost", "expensive", "hike", "shortage", "涨价", "降价",
    "价格", "成本", "短缺", "合约价", "asp", "bom", "supply"
]

# PC 核心关键词
PC_KEYWORDS = [
    # 笔记本核心
    "laptop", "notebook", "ultrabook", "chromebook", "macbook", "ai pc", "copilot+ pc",
    "notebooks", "laptops", "portable", "thin and light", "gaming laptop", "workstation",
    "笔记本", "轻薄本", "游戏本", "商务本", "二合一",
    # OEM
    "lenovo", "thinkpad", "yoga", "legion", "dell", "xps", "latitude", "alienware",
    "hp", "hewlett", "elitebook", "probook", "spectre", "omen", "asus", "zenbook",
    "vivobook", "rog", "tuf", "acer", "swift", "predator", "msi", "razer", "blade",
    "samsung galaxy book", "huawei matebook", "honor magicbook", "xiaomi notebook",
    "联想", "戴尔", "惠普", "华硕", "宏碁", "机械革命", "神舟", "荣耀", "华为",
    # ODM
    "quanta", "compal", "wistron", "pegatron", "inventec", "huaqin", "luxshare",
    "广达", "仁宝", "纬创", "和硕", "英业达", "华勤", "立讯", "翼辉",
    # AI / AI PC / 芯片
    "ai pc", "npu", "copilot", "snapdragon x", "qualcomm", "lunar lake", "arrow lake",
    "meteor lake", "strix point", "hawk point", "ryzen ai", "core ultra", "intel vpu",
    "hexagon npu", "40 tops", "45 tops", "npu tops", "on-device ai", "local ai",
    "骁龙", "锐龙 ai", "酷睿 ultra", "端侧 ai", "本地 ai",
    # 相关硬件但仍偏本本
    "battery", "oled laptop", "laptop gpu", "mobile rtx", "mxm",
]

CATEGORIES = {
    "AI与芯片": [
        "ai pc", "npu", "copilot", "snapdragon", "qualcomm", "lunar lake", "ryzen ai",
        "core ultra", "tops", "on-device", "端侧", "本地 ai", "骁龙", "npu"
    ],
    "OEM品牌": [
        "lenovo", "dell", "hp", "asus", "acer", "msi", "razer", "samsung", "huawei",
        "联想", "戴尔", "惠普", "华硕", "宏碁", "thinkpad", "xps", "zenbook", "legion"
    ],
    "ODM代工": [
        "quanta", "compal", "wistron", "pegatron", "inventec", "huaqin", "luxshare",
        "广达", "仁宝", "纬创", "和硕", "英业达", "华勤", "立讯", "odm"
    ],
    "成本价格": [
        "price", "cost", "涨价", "降价", "价格", "成本", "短缺", "shortage", "asp", "bom"
    ],
    "市场出货": [
        "shipment", "market", "出货", "销量", "份额", "idc", "canalys", "counterpoint"
    ],
    "产品发布": [
        "launch", "unveil", "announce", "发布", "上市", "首发", "新款", "refresh"
    ],
}

CATEGORY_EN = {
    "AI与芯片": "AI & Chips",
    "OEM品牌": "OEM Brands",
    "ODM代工": "ODM",
    "成本价格": "Cost & Price",
    "市场出货": "Shipments",
    "产品发布": "Launches",
    "综合": "General",
}

_KW_RE_CACHE = {}


def _kw_hit(text: str, kw: str) -> bool:
    """关键词命中判断：拉丁词按整词匹配（允许复数），中文按子串匹配"""
    kw = (kw or "").strip().lower()
    if not kw:
        return False
    if re.search(r"[\u4e00-\u9fff]", kw):
        return kw in text
    pattern = _KW_RE_CACHE.get(kw)
    if pattern is None:
        pattern = re.compile(
            r"(?<![a-z0-9])" + re.escape(kw) + r"(?:s|es)?(?![a-z0-9])"
        )
        _KW_RE_CACHE[kw] = pattern
    return bool(pattern.search(text))


def is_relevant(title: str, summary: str = "") -> bool:
    text = (title + " " + summary).lower()
    # 去掉媒体来源署名，避免“据外媒 NoteBook Check 报道”之类的来源名被当成关键词
    text = re.sub(
        r"notebook\s*check|laptop\s*mag|tom'?s\s*hardware|tom'?s\s*guide|"
        r"pc\s*world|windows\s*central|digital\s*trends|techspot|zdnet|pcmag|"
        r"engadget|the\s*verge",
        " ",
        text,
    )
    # 硬排除明显无关
    exclude = [
        "ferrari", "electric car", "expressvpn", "vpn deal",
        "microsoft project professional", "word, excel, powerpoint",
        "instagram", "facebook", "儿童沉迷", "起诉 meta",
        "mortal shell", "sinking city", "viper v4 pro", "zalman cnps",
        "iphone", "smartphone only", "carrier pidge",
        "马自达", "享界", "鸿蒙智行", "电动汽车", "充电桩",
        "google maps", "spaceflight", "spacex",
        "股票代码", "持股比例", "市值",
        "喜加一", "free to play", "free-to-play",
    ]
    if any(ex in text for ex in exclude):
        return False

    # 强信号：直接关于 PC / 笔记本 / 核心硬件，单条命中即通过
    strong_keys = [
        "laptop", "notebook", "macbook", "ultrabook", "chromebook", "ai pc",
        "gaming laptop", "thinkpad", "yoga", "xps", "latitude", "elitebook",
        "zenbook", "vivobook", "spectre", "omen", "legion", "framework laptop",
        "笔记本", "轻薄本", "游戏本", "商务本", "二合一",
        "mini pc", "gaming pc", "prebuilt", "desktop pc", "workstation",
        "snapdragon x", "ryzen ai", "core ultra", "lunar lake", "panther lake",
        "strix point", "copilot+", "npu", "端侧",
        "quanta", "compal", "wistron", "pegatron", "inventec", "huaqin",
        "广达", "仁宝", "纬创", "和硕", "英业达", "华勤", "立讯", "odm",
        "ddr5", "dram", "hbm", "ssd", "nand", "laptop gpu", "laptop cpu",
        "mobile rtx", "rtx 50", "rtx 40", "rtx 30",
        "pc market", "notebook shipment",
        "windows on arm", "windows 11", "windows 12",
        "cpu", "gpu", "graphics card", "显卡", "处理器", "散热器", "cooler",
        "heatsink", "motherboard", "主板", "内存", "memory", "power supply", "psu",
        "monitor", "显示器", "键盘", "鼠标", "机箱",
        "chipset", "芯片组", "rtx", "radeon", "geforce",
    ]
    if any(_kw_hit(text, k) for k in strong_keys):
        return True

    # 弱信号：OEM/芯片/部件词，至少命中 2 个，或命中 1 个且带价格/出货语境
    weak_pc_keys = [
        "lenovo", "dell", "hp", "asus", "acer", "msi", "razer",
        "联想", "戴尔", "惠普", "华硕", "宏碁",
        "intel", "amd", "nvidia", "qualcomm", "snapdragon",
        "processor", "desktop", "rtx", "radeon", "geforce",
        "硬盘", "芯片", "半导体",
    ]
    weak_context_keys = [
        "涨价", "短缺", "出货", "shipment", "price", "cost", "asp", "bom",
    ]
    pc_hits = sum(1 for k in weak_pc_keys if _kw_hit(text, k))
    ctx_hits = sum(1 for k in weak_context_keys if _kw_hit(text, k))
    return pc_hits >= 2 or (pc_hits >= 1 and ctx_hits >= 1)


def is_history_entry_relevant(e: dict) -> bool:
    """用历史条目的中英文标题/摘要综合判断相关性"""
    title = " ".join(str(e.get(k) or "") for k in ("title", "title_zh", "title_en"))
    summary = " ".join(str(e.get(k) or "") for k in ("summary", "summary_zh", "summary_en"))
    return is_relevant(title, summary)


def is_cost_related(title: str, summary: str = "") -> bool:
    text = (title + " " + summary).lower()
    strong = [
        "price", "pricing", "cost", "expensive", "hike", "shortage", "涨价", "降价",
        "价格", "成本", "短缺", "合约价", "现货", "bom", "memory crunch", "asps",
        "$", "美元", "元", "涨至", "降至", "supply chain"
    ]
    return any(kw.lower() in text for kw in strong)

def get_category(title: str, summary: str = "") -> str:
    text = (title + " " + summary).lower()
    # 优先判断成本类
    if is_cost_related(title, summary):
        return "成本价格"
    for cat, kws in CATEGORIES.items():
        if cat == "成本价格":
            continue
        if any(kw.lower() in text for kw in kws):
            return cat
    return "综合"

def clean_text(text: str, max_len: int = 200) -> str:
    if not text:
        return ""
    text = re.sub(r'<[^>]+>', '', text)
    text = html.unescape(text).strip()
    text = re.sub(r'\s+', ' ', text)
    if len(text) > max_len:
        text = text[:max_len].rsplit(' ', 1)[0] + "…"
    return text

def call_qwen(prompt: str, max_tokens: int = 120) -> str:
    try:
        resp = requests.post(
            OLLAMA_URL,
            json={
                "model": MODEL_NAME,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.3, "num_predict": max_tokens}
            },
            timeout=90
        )
        resp.raise_for_status()
        return resp.json().get("response", "").strip()
    except Exception as e:
        print(f"    模型调用失败: {e}")
        return ""

def enhance_reason(title: str, summary: str, category: str, cost_flag: bool) -> str:
    angle = "成本与供应链角度" if cost_flag else "行业价值角度"
    prompt = f"""你是 PC 硬件编辑。请为下面的新闻写 1 句中文推荐理由。

要求：
- 基于新闻内容本身，不要编造文中没有的信息
- 不要复述标题
- 从{angle}说明为什么值得关注
- 客观、简洁，不超过 50 字
- 直接输出理由，不要前缀

标题：{title}
摘要：{summary or '无'}
分类：{category}

推荐理由："""
    result = call_qwen(prompt, 90)
    if not result:
        return default_reason(category, cost_flag)
    result = result.replace("推荐理由：", "").replace("推荐理由", "").strip()
    result = result.strip('"').strip("'").strip()
    if not result:
        return default_reason(category, cost_flag)

    # 方案 C：规则校验 — 防止幻觉
    # 如果 AI 理由提到了成本/供应链/价格类词汇，但原文里完全没有相关关键词，
    # 说明是强行关联的幻觉，降级为默认理由
    cost_halluc_keywords = [
        "成本", "供应链", "价格上涨", "涨价", "降价", "利润",
        "整机成本", "代工成本", "出货成本", "采购成本",
    ]
    # 原文中真实出现的成本信号词
    real_cost_keywords = [
        "cost", "price", "pricing", "$", "€", "£", "¥", "rmb",
        "涨价", "降价", "价格", "成本", "售价", "定价", "优惠",
        "折扣", "dollar", "usd", "人民币", "供应链", "代工",
    ]
    text = (title + " " + (summary or "")).lower()
    has_real_cost = any(k.lower() in text for k in real_cost_keywords)
    mentions_cost_in_reason = any(k in result for k in cost_halluc_keywords)

    if mentions_cost_in_reason and not has_real_cost and not cost_flag:
        # AI 强行扯成本，但原文根本没提价格相关 → 用默认理由
        return default_reason(category, cost_flag)

    return result[:85]

def default_reason(category: str, cost_flag: bool = False) -> str:
    if cost_flag or category == "成本价格":
        return "涉及价格或供应链变化，对笔记本整机成本与出货影响较大。"
    return {
        "AI与芯片": "AI PC / NPU / 端侧算力相关，影响下一代笔记本产品定义。",
        "OEM品牌": "联想/戴尔/惠普/华硕等品牌动态，关注产品与出货策略。",
        "ODM代工": "广达/仁宝/纬创/华勤等代工厂动态，反映笔记本供应链走势。",
        "市场出货": "笔记本出货与市场份额数据，反映真实需求。",
        "产品发布": "笔记本新品发布，关注定位、配置与价格。",
        "成本价格": "价格与成本相关，影响整机定价与利润。",
        "综合": "笔记本电脑行业相关资讯。",
    }.get(category, "笔记本电脑行业相关资讯。")


def generate_daily_briefing(entries: list) -> dict:
    """
    用 Qwen 生成每日行业简报。
    返回 {"zh": {"summary": "...", "highlights": [...]}, "en": {...}}
    失败返回空 dict。
    """
    if not entries or not USE_OLLAMA:
        return {}

    # 取前 20 条作为输入素材（太多会超 token）
    items_text = ""
    for i, e in enumerate(entries[:20]):
        items_text += f"{i+1}. [{e['category']}] {e['title']} - {e.get('summary','')[:120]}\n"

    prompt_zh = f"""你是 PC 行业资深分析师。以下是本周抓取的 {len(entries[:20])} 条 PC/笔记本行业新闻，请生成一份中文简报。

输出格式（严格按此格式）：
===摘要===
(200字以内的行业综述，串联本周最重要的动态，指出趋势和关注点)

===要点===
1. (第一点，25字以内)
2. (第二点，25字以内)
3. (第三点，25字以内)

新闻列表：
{items_text}"""

    raw = call_qwen(prompt_zh, 500)
    if not raw:
        return {}

    # 解析结果
    summary = ""
    highlights = []
    try:
        parts = raw.split("===摘要===")
        if len(parts) > 1:
            rest = parts[1].split("===要点===")
            summary = rest[0].strip()
            if len(rest) > 1:
                for line in rest[1].strip().split("\n"):
                    line = line.strip()
                    if line and line[0].isdigit() and "." in line[:3]:
                        h = line.split(".", 1)[1].strip()
                        if h:
                            highlights.append(h)
    except Exception:
        pass

    if not summary:
        summary = raw[:200]

    # 生成英文版本
    summary_en = translate_with_qwen(summary, "en", max_tokens=400)
    if is_mostly_chinese(summary_en):
        summary_en = ""
    highlights_en = []
    for h in highlights:
        he = translate_with_qwen(h, "en", max_tokens=120)
        if he and not is_mostly_chinese(he):
            highlights_en.append(he)

    return {
        "zh": {"summary": summary, "highlights": highlights[:3]},
        "en": {
            "summary": summary_en,
            "highlights": highlights_en,
        },
    }


def default_briefing(entries: list) -> dict:
    """无 AI 时的默认简报"""
    if not entries:
        return {}
    cost_n = sum(1 for e in entries if e.get("cost_flag"))
    cat_counts = {}
    for e in entries:
        c = e["category"]
        cat_counts[c] = cat_counts.get(c, 0) + 1
    top_cat = max(cat_counts.items(), key=lambda x: x[1])[0] if cat_counts else "综合"
    top_cat_en = CATEGORY_EN.get(top_cat, top_cat)
    brands = {}
    for e in entries:
        b = e.get("brand")
        if b:
            brands[b] = brands.get(b, 0) + 1
    top_brand = max(brands.items(), key=lambda x: x[1])[0] if brands else "—"

    summary_zh = f"本周共聚合 {len(entries)} 条 PC 行业资讯，其中成本价格相关 {cost_n} 条。{top_cat}类新闻最多，{top_brand}相关动态较为活跃。建议重点关注成本端变化与新品发布节奏。"
    summary_en = f"This week we aggregated {len(entries)} PC industry news, including {cost_n} cost/price related items. {top_cat_en} leads by category, with {top_brand} being the most mentioned brand. Focus on cost changes and new product launches."

    highlights_zh = [
        f"共 {len(entries)} 条资讯，覆盖 {len(cat_counts)} 个分类",
        f"成本价格相关 {cost_n} 条，占比 {round(cost_n/len(entries)*100, 1)}%",
        f"热门品牌：{top_brand}",
    ]
    highlights_en = [
        f"{len(entries)} news across {len(cat_counts)} categories",
        f"{cost_n} cost/price related ({round(cost_n/len(entries)*100, 1)}%)",
        f"Top brand: {top_brand}",
    ]

    return {
        "zh": {"summary": summary_zh, "highlights": highlights_zh},
        "en": {"summary": summary_en, "highlights": highlights_en},
    }


def is_mostly_chinese(s: str) -> bool:
    if not s:
        return False
    cn = sum(1 for c in s if "一" <= c <= "鿿")
    return cn > max(2, len(s) * 0.15)


def translate_with_qwen(text: str, to_lang: str, max_tokens: int = 300) -> str:
    """to_lang: 'zh' or 'en'"""
    if not text or not text.strip():
        return text
    if to_lang == "zh":
        prompt = f"""将下面的英文翻译成简洁自然的中文，只输出译文，不要解释：\n\n{text[:800]}"""
    else:
        prompt = f"""Translate the following Chinese into clear, concise English. Output only the translation:\n\n{text[:800]}"""
    result = call_qwen(prompt, max_tokens=max_tokens)
    return result.strip() if result else text


def bilingual_fields(title: str, summary: str, reason: str, cost_flag: bool, category: str):
    """Return title_zh, title_en, summary_zh, summary_en, reason_zh, reason_en"""
    if is_mostly_chinese(title):
        title_zh, title_en = title, (translate_with_qwen(title, "en") if USE_OLLAMA else title)
    else:
        title_en, title_zh = title, (translate_with_qwen(title, "zh") if USE_OLLAMA else title)

    if summary:
        if is_mostly_chinese(summary):
            summary_zh, summary_en = summary, (translate_with_qwen(summary, "en") if USE_OLLAMA else summary)
        else:
            summary_en, summary_zh = summary, (translate_with_qwen(summary, "zh") if USE_OLLAMA else summary)
    else:
        summary_zh, summary_en = "", ""

    # reason is usually Chinese from our prompts; make EN version
    reason_zh = reason or default_reason(category, cost_flag)
    if USE_OLLAMA and reason_zh:
        reason_en = translate_with_qwen(reason_zh, "en") or reason_zh
    else:
        reason_en = reason_zh

    return title_zh, title_en, summary_zh, summary_en, reason_zh, reason_en


def extract_image(entry) -> str:
    """从 RSS entry 中提取图片 URL，找不到返回空字符串"""
    # media:thumbnail / media:content
    for media_key in ["media_thumbnail", "media_content"]:
        media_list = entry.get(media_key, [])
        if media_list:
            url = media_list[0].get("url", "")
            if url and url.startswith("http"):
                return url
    # enclosure (image type)
    for enc in entry.get("enclosures", []):
        href = enc.get("href", "")
        mtype = enc.get("type", "")
        if href.startswith("http") and ("image" in mtype or href.lower().endswith((".jpg", ".jpeg", ".png", ".webp"))):
            return href
    # <img> inside summary/content
    for field in ["summary", "content", "description", "summary_detail"]:
        raw = entry.get(field, "")
        if isinstance(raw, dict):
            raw = raw.get("value", "")
        if raw:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', raw)
            if m:
                url = m.group(1)
                if url.startswith("http"):
                    return url
                if url.startswith("//"):
                    return "https:" + url
    return ""


# 品牌 → 域名映射，用于通过 Google favicon 服务获取 logo
BRAND_DOMAINS = {
    # OEM
    "lenovo": "lenovo.com", "联想": "lenovo.com",
    "dell": "dell.com", "戴尔": "dell.com",
    "hp ": "hp.com", "hewlett packard": "hp.com", "惠普": "hp.com",
    "asus": "asus.com", "华硕": "asus.com",
    "acer": "acer.com", "宏碁": "acer.com",
    "msi": "msi.com", "微星": "msi.com",
    "razer": "razer.com",
    "samsung": "samsung.com", "三星": "samsung.com",
    "apple": "apple.com", "苹果": "apple.com",
    "framework": "frame.work",
    "lg ": "lg.com", "lg gram": "lg.com",
    # 芯片
    "intel": "intel.com", "英特尔": "intel.com",
    "amd": "amd.com", "超威": "amd.com",
    "nvidia": "nvidia.com", "英伟达": "nvidia.com",
    "qualcomm": "qualcomm.com", "高通": "qualcomm.com",
    "snapdragon": "qualcomm.com",
    "mediatek": "mediatek.com", "联发科": "mediatek.com",
    # 存储
    "micron": "micron.com", "美光": "micron.com",
    "samsung": "samsung.com",
    "sk hynix": "skhynix.com", "海力士": "skhynix.com",
    "crucial": "crucial.com",
    "kingston": "kingston.com", "金士顿": "kingston.com",
    "western digital": "wd.com", "wd ": "wd.com", "西数": "wd.com",
    "seagate": "seagate.com", "希捷": "seagate.com",
    "kioxia": "kioxia.com", "铠侠": "kioxia.com",
    # ODM
    "quanta": "quanta.com", "广达": "quanta.com",
    "compal": "compal.com", "仁宝": "compal.com",
    "wistron": "wistron.com", "纬创": "wistron.com",
    "pegatron": "pegatron.com", "和硕": "pegatron.com",
    "inventec": "inventec.com", "英业达": "inventec.com",
    "huaqin": "huaqin.com", "华勤": "huaqin.com",
    "luxshare": "luxshare.com.cn", "立讯": "luxshare.com.cn",
    # OS / 平台
    "microsoft": "microsoft.com", "微软": "microsoft.com",
    "windows": "microsoft.com",
    "google": "google.com", "谷歌": "google.com",
    # 其他
    "asrock": "asrock.com",
    "gigabyte": "gigabyte.com", "技嘉": "gigabyte.com",
    "corsair": "corsair.com", "海盗船": "corsair.com",
    "logitech": "logitech.com", "罗技": "logitech.com",
    "sony": "sony.com", "索尼": "sony.com",
    "huawei": "huawei.com", "华为": "huawei.com",
    "xiaomi": "mi.com", "小米": "mi.com",
    "tcl": "tcl.com",
    "honor": "honor.com", "荣耀": "honor.com",
}

# 缓存已生成的 logo URL
_brand_cache = {}


def detect_brand(title: str, summary: str = "") -> str:
    """检测新闻中涉及的品牌，返回品牌名（用于显示），无匹配返回空字符串"""
    cache_key = title[:80] + summary[:80]
    if cache_key in _brand_cache:
        return _brand_cache[cache_key]

    text = (title + " " + summary).lower()
    for brand, domain in BRAND_DOMAINS.items():
        if brand in text:
            _brand_cache[cache_key] = brand.strip()
            return brand.strip()
    _brand_cache[cache_key] = ""
    return ""


def brand_logo_url(brand: str) -> str:
    """获取品牌 logo 的主 URL（favicon.im，国内可访问）"""
    if not brand:
        return ""
    domain = BRAND_DOMAINS.get(brand, brand)
    return f"https://favicon.im/{domain}?larger=true"


def brand_logo_fallback(brand: str) -> str:
    """获取备用 logo URL（国内 CDN）"""
    if not brand:
        return ""
    domain = BRAND_DOMAINS.get(brand, brand)
    return f"https://api.iowen.cn/favicon/{domain}.png"


def fetch_stock_price() -> dict:
    """
    获取联想集团（00992.HK）股价，失败返回空 dict。
    多源回退：Yahoo Finance → 新浪财经 → 腾讯财经
    """
    from datetime import datetime as dt, timezone as tz, timedelta as td
    now_cn = dt.now(tz(td(hours=8)))

    # 1. Yahoo Finance（海外源，CI 环境好）
    try:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/0992.HK"
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        if resp.status_code == 200:
            data = resp.json()
            meta = data.get("chart", {}).get("result", [{}])[0].get("meta", {})
            if meta:
                price = meta.get("regularMarketPrice")
                prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
                currency = meta.get("currency", "HKD")
                ts = meta.get("regularMarketTime")
                if price and prev_close:
                    change = price - prev_close
                    change_pct = change / prev_close * 100
                    market_time = dt.fromtimestamp(ts, tz(td(hours=8))).strftime("%m-%d %H:%M") if ts else ""
                    return {
                        "price": round(price, 2),
                        "change": round(change, 2),
                        "change_pct": round(change_pct, 2),
                        "currency": currency,
                        "symbol": "00992.HK",
                        "name": "联想集团",
                        "time": market_time,
                        "up": change >= 0,
                    }
    except Exception as e:
        print(f"[WARN] 股价 Yahoo 源失败: {e}")

    # 2. 新浪财经（国内源，格式：rt_hk00992）
    try:
        url = "https://hq.sinajs.cn/list=rt_hk00992"
        headers = {"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        resp.encoding = "gbk"
        text = resp.text
        if '="' in text:
            parts = text.split('"')[1].split(",")
            if len(parts) >= 7:
                # 格式: 0-名称 1-今开 2-昨收 3-当前价 4-最高 5-最低 6-...
                price = float(parts[3])
                prev_close = float(parts[2])
                change = price - prev_close
                change_pct = (change / prev_close * 100) if prev_close else 0
                market_time = now_cn.strftime("%m-%d %H:%M")
                return {
                    "price": round(price, 2),
                    "change": round(change, 2),
                    "change_pct": round(change_pct, 2),
                    "currency": "HKD",
                    "symbol": "00992.HK",
                    "name": "联想集团",
                    "time": market_time,
                    "up": change >= 0,
                }
    except Exception as e:
        print(f"[WARN] 股价新浪源失败: {e}")

    # 3. 腾讯财经（国内备源）
    try:
        url = "https://qt.gtimg.cn/q=r_hk00992"
        headers = {"User-Agent": "Mozilla/5.0"}
        resp = requests.get(url, headers=headers, timeout=8)
        resp.encoding = "gbk"
        text = resp.text
        if '~' in text:
            parts = text.split('"')[1].split("~") if '"' in text else text.split("~")
            if len(parts) >= 32:
                # 腾讯港股格式: 3-当前价 4-昨收 5-今开 ...
                price = float(parts[3])
                prev_close = float(parts[4])
                change = price - prev_close
                change_pct = (change / prev_close * 100) if prev_close else 0
                market_time = now_cn.strftime("%m-%d %H:%M")
                return {
                    "price": round(price, 2),
                    "change": round(change, 2),
                    "change_pct": round(change_pct, 2),
                    "currency": "HKD",
                    "symbol": "00992.HK",
                    "name": "联想集团",
                    "time": market_time,
                    "up": change >= 0,
                }
    except Exception as e:
        print(f"[WARN] 股价腾讯源失败: {e}")

    print("[WARN] 所有股价数据源均失败")
    return {}


def fetch_entries(max_items: int = 55):
    entries = []
    headers = {"User-Agent": "Mozilla/5.0 (compatible; PC-HOT-Bot/1.4)"}

    for source_name, url in RSS_SOURCES:
        try:
            print(f"抓取 {source_name} ...")
            resp = requests.get(url, headers=headers, timeout=18)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
            count = 0
            for entry in feed.entries[:28]:
                title = entry.get("title", "").strip()
                summary = entry.get("summary", entry.get("description", ""))
                link = entry.get("link", "")
                published = entry.get("published_parsed") or entry.get("updated_parsed")
                if not title or not is_relevant(title, summary):
                    continue
                dt = None
                if published:
                    try:
                        dt = datetime(*published[:6], tzinfo=timezone.utc)
                    except Exception:
                        pass
                cost_flag = is_cost_related(title, summary)
                cat = get_category(title, summary)
                image = extract_image(entry)
                brand = detect_brand(title, summary)
                entries.append({
                    "title": title,
                    "summary": clean_text(summary),
                    "link": link,
                    "source": source_name,
                    "dt": dt or datetime.now(timezone.utc),
                    "category": cat,
                    "cost_flag": cost_flag,
                    "reason": "",
                    "image": image,
                    "brand": brand,
                })
                count += 1
            print(f"  → {count} 条")
        except Exception as e:
            print(f"  失败: {e}")

    # 去重 + 成本优先排序
    seen = set()
    unique = []
    def _laptop_boost(e):
        t = (e["title"] + " " + e.get("summary", "")).lower()
        strong = ["laptop", "notebook", "ai pc", "thinkpad", "笔记本", "legion", "xps", "zenbook"]
        return 0 if any(s in t for s in strong) else 1
    for e in sorted(entries, key=lambda x: (_laptop_boost(x), not x["cost_flag"], -x["dt"].timestamp())):
        key = re.sub(r'[^a-z0-9\u4e00-\u9fff]', '', e["title"].lower())[:50]
        if key not in seen:
            seen.add(key)
            unique.append(e)
        if len(unique) >= max_items:
            break
    return unique

def heat_score(rank: int, cost_flag: bool = False) -> int:
    base = [245, 210, 175, 145, 120, 100, 85, 72, 60, 52, 45, 40, 35, 30, 26, 22]
    score = base[rank] if rank < len(base) else max(15, 25 - rank)
    if cost_flag:
        score = min(255, score + 25)  # 成本类加权
    return score

def load_history(max_items=500):
    """读取 data/news_history.jsonl，返回列表（最多 max_items 条，按时间倒序）"""
    history_path = Path("data/news_history.jsonl")
    if not history_path.exists():
        return []
    items = []
    for line in history_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            items.append(json.loads(line))
        except Exception:
            continue
    items.sort(
        key=lambda x: x.get("published_at", x.get("first_collected_at", "")),
        reverse=True,
    )
    return items[:max_items]


def render_html(entries, history=None, briefing=None, competitor_data=None, price_radar=None, *, live_quotes=True):
    now = datetime.now(timezone(timedelta(hours=8)))
    weekday = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][now.weekday()]
    history_json = json.dumps(history or [], ensure_ascii=False)
    brand_domains_json = json.dumps(BRAND_DOMAINS, ensure_ascii=False)

    # 数据来源列表
    source_list_html = " · ".join(
        f'<a href="{html.escape(url)}" target="_blank" rel="noopener">{html.escape(name)}</a>'
        for name, url in RSS_SOURCES
    )

    # 品牌热度统计（右栏）
    brand_counts = {}
    for e in entries:
        b = e.get("brand")
        if b:
            brand_counts[b] = brand_counts.get(b, 0) + 1
    top_brands = sorted(brand_counts.items(), key=lambda x: -x[1])[:8]
    max_brand_count = top_brands[0][1] if top_brands else 1
    brand_rank_html = ""
    for i, (brand, count) in enumerate(top_brands):
        rank_class = "brand-rank-top" if i < 3 else ""
        bar_width = int(count / max_brand_count * 100)
        brand_domain = BRAND_DOMAINS.get(brand, brand)
        initial = brand[0].upper()
        brand_rank_html += f"""
          <div class="brand-rank-item">
            <span class="brand-rank-num {rank_class}">{i+1}</span>
            <div class="brand-rank-avatar">
              <img src="{html.escape(brand_logo_url(brand))}" data-domain="{html.escape(brand_domain)}" data-try="0" alt="{html.escape(brand)}" loading="lazy" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'">
              <span class="brand-rank-initial" style="display:none">{initial}</span>
            </div>
            <div class="brand-rank-info">
              <div class="brand-rank-name">{html.escape(brand)}</div>
              <div class="brand-rank-bar"><div class="brand-rank-bar-fill" style="width:{bar_width}%"></div></div>
            </div>
            <span class="brand-rank-count">{count}</span>
          </div>"""
    if not top_brands:
        brand_rank_html = '<p class="sidebar-empty">暂无品牌数据</p>'

    # 分类占比统计（右栏）
    cat_counts = {}
    for e in entries:
        c = e["category"]
        cat_counts[c] = cat_counts.get(c, 0) + 1
    total_entries = len(entries)
    cat_stat_html = ""
    CATEGORY_ORDER = ["AI与芯片", "OEM品牌", "ODM代工", "成本价格", "市场出货", "产品发布", "综合"]
    cat_colors = {
        "AI与芯片": "#8b5cf6", "OEM品牌": "#3b82f6", "ODM代工": "#06b6d4",
        "成本价格": "#f59e0b", "市场出货": "#10b981", "产品发布": "#ec4899", "综合": "#64748b"
    }
    for cat in CATEGORY_ORDER:
        if cat not in cat_counts: continue
        count = cat_counts[cat]
        pct = round(count / total_entries * 100, 1) if total_entries else 0
        color = cat_colors.get(cat, "#64748b")
        cat_stat_html += f"""
          <div class="cat-stat-item" data-cat-key="{html.escape(cat)}">
            <div class="cat-stat-label">
              <span class="cat-stat-dot" style="background:{color}"></span>
              <span>{html.escape(cat)}</span>
              <span class="cat-stat-num">{count}</span>
            </div>
            <div class="cat-stat-bar"><div class="cat-stat-bar-fill" style="width:{pct}%;background:{color}"></div></div>
          </div>"""

    # 分类标签（左栏用，带计数）
    cat_tags = ""
    for cat in CATEGORIES:
        if cat not in cat_counts: continue
        count = cat_counts[cat]
        cat_tags += f'<button class="tag-btn" data-filter="{html.escape(cat)}">{html.escape(cat)} ({count})</button>'

    # 股价卡片（右栏）
    stock = fetch_stock_price() if live_quotes else {}
    if stock:
        up_class = "stock-up" if stock["up"] else "stock-down"
        arrow = "↑" if stock["up"] else "↓"
        sign = "+" if stock["up"] else ""
        stock_html = f"""
        <div class="sidebar-section stock-card">
          <div class="stock-header">
            <div class="stock-title">
              <span class="stock-name">{html.escape(stock['name'])}</span>
              <span class="stock-symbol">{stock['symbol']}</span>
            </div>
            <span class="stock-currency">{stock['currency']}</span>
          </div>
          <div class="stock-price-row">
            <span class="stock-price">{stock['price']}</span>
            <span class="stock-change {up_class}">{arrow} {sign}{stock['change']} ({sign}{stock['change_pct']}%)</span>
          </div>
          <div class="stock-time">{stock['time']}</div>
        </div>"""
    else:
        stock_html = ""

    # AI 每日简报（中栏顶部）
    briefing_html = ""
    if briefing:
        bz = briefing.get("zh", {})
        be = briefing.get("en", {})
        summary_zh = bz.get("summary", "")
        summary_en = be.get("summary", "")
        highlights_zh = bz.get("highlights", [])
        highlights_en = be.get("highlights", [])
        # 英文翻译失败时回退到中文，保证切换后仍有内容
        if not summary_en.strip():
            summary_en = summary_zh
        if len(highlights_en) < len(highlights_zh):
            highlights_en = list(highlights_zh)
        hl_html_zh = "".join(f'<li class="lang-zh">{html.escape(h)}</li>' for h in highlights_zh)
        hl_html_en = "".join(f'<li class="lang-en" style="display:none">{html.escape(h)}</li>' for h in highlights_en)
        briefing_html = f"""
        <div class="briefing-card">
          <div class="briefing-header">
            <span class="briefing-icon" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 5h13a2 2 0 0 1 2 2v11a2 2 0 0 0 2-2V8"></path><path d="M4 5v13a2 2 0 0 0 2 2h13a2 2 0 0 1-2-2V5H4z"></path><path d="M8 9h6M8 12h6M8 15h4"></path></svg></span>
            <span class="briefing-title" data-i18n="dailyBriefing">今日行业简报</span>
            <span class="briefing-badge" data-i18n="aiGenerated">AI 生成</span>
          </div>
          <div class="briefing-summary">
            <span class="lang-zh">{html.escape(summary_zh)}</span>
            <span class="lang-en" style="display:none">{html.escape(summary_en)}</span>
          </div>
          <ul class="briefing-highlights">
            {hl_html_zh}
            {hl_html_en}
          </ul>
        </div>"""

    # 价格雷达（右栏分栏）
    price_radar_inner = '<p class="sidebar-empty" data-i18n="noData">暂无数据</p>'
    if price_radar and price_radar.get("by_brand"):
        max_count = max(c for _, c in price_radar["by_brand"]) if price_radar["by_brand"] else 1
        brand_items = ""
        for brand, count in price_radar["by_brand"]:
            bw = int(count / max_count * 100)
            brand_items += f"""
            <div class="price-radar-item">
              <span class="price-radar-name">{html.escape(brand)}</span>
              <div class="price-radar-bar"><div class="price-radar-bar-fill" style="width:{bw}%"></div></div>
              <span class="price-radar-count">{count}</span>
            </div>"""
        price_radar_inner = f"""
          <div class="price-radar-meta">
            <span data-i18n="priceToday">本周 {price_radar['today_count']} 条</span>
            <span data-i18n="priceRecent">近7天 {price_radar['recent_count']} 条</span>
          </div>
          <div class="price-radar-list">
            {brand_items}
          </div>"""

    # 竞品动态对比（右栏分栏）
    competitor_inner = '<p class="sidebar-empty" data-i18n="noData">暂无数据</p>'
    if competitor_data and competitor_data.get("brands"):
        comp_items = ""
        max_total = max(b["total"] for b in competitor_data["brands"]) if competitor_data["brands"] else 1
        for b in competitor_data["brands"]:
            name = b["name"]
            total = b["total"]
            bw = int(total / max_total * 100)
            domain = BRAND_DOMAINS.get(name, name)
            initial = name[0].upper()
            # 趋势小图：用 7 个 div 的高度表示
            trend_bars = ""
            max_t = max(b["trend7"]) if max(b["trend7"]) > 0 else 1
            for v in b["trend7"]:
                h = int(v / max_t * 100) if max_t > 0 else 0
                trend_bars += f'<div class="comp-trend-bar" style="height:{max(10,h)}%"></div>'
            comp_items += f"""
            <div class="comp-item">
              <div class="comp-brand-row">
                <div class="comp-avatar">
                  <img src="{html.escape(brand_logo_url(name))}" data-domain="{html.escape(domain)}" data-try="0" alt="{html.escape(name)}" loading="lazy" onerror="this.style.display='none';this.nextElementSibling.style.display='flex'">
                  <span class="comp-avatar-init" style="display:none">{initial}</span>
                </div>
                <span class="comp-name">{html.escape(name)}</span>
                <span class="comp-count">{total}</span>
              </div>
              <div class="comp-bar-row">
                <div class="comp-bar"><div class="comp-bar-fill" style="width:{bw}%"></div></div>
              </div>
              <div class="comp-trend-row">
                {trend_bars}
              </div>
            </div>"""
        competitor_inner = f"""
          <div class="pane-meta"><span data-i18n="compDays">近30天</span></div>
          <div class="comp-list">
            {comp_items}
          </div>"""

    # 右栏分栏卡片：价格雷达 / 竞品动态 / 品牌热度 / 分类分布
    insight_html = f"""
    <div class="insight-card" id="insightCard">
      <div class="insight-tabs" role="tablist">
        <button type="button" class="insight-tab active" data-insight="radar" data-i18n="tabRadar">价格雷达</button>
        <button type="button" class="insight-tab" data-insight="compete" data-i18n="tabCompete">竞品动态</button>
        <button type="button" class="insight-tab" data-insight="brands" data-i18n="tabBrands">品牌热度</button>
        <button type="button" class="insight-tab" data-insight="cats" data-i18n="tabCats">分类分布</button>
      </div>
      <div class="insight-pane active" data-pane="radar">{price_radar_inner}</div>
      <div class="insight-pane" data-pane="compete">{competitor_inner}</div>
      <div class="insight-pane" data-pane="brands"><div class="brand-rank-list">{brand_rank_html}</div></div>
      <div class="insight-pane" data-pane="cats"><div class="cat-stat-list">{cat_stat_html}</div></div>
    </div>"""

    # 热榜：成本相关优先展示
    cost_entries = [e for e in entries if e["cost_flag"]]
    other_entries = [e for e in entries if not e["cost_flag"]]
    hot_candidates = (cost_entries + other_entries)[:10]

    hot_html = ""
    for i, e in enumerate(hot_candidates[:8]):
        # 奖牌等级
        if i == 0:
            medal_class = "medal-gold"
        elif i == 1:
            medal_class = "medal-silver"
        elif i == 2:
            medal_class = "medal-bronze"
        else:
            medal_class = ""
        # 热度等级 (1-5)
        hs = heat_score(i, e['cost_flag'])
        if hs >= 200:
            heat_level = 1
        elif hs >= 150:
            heat_level = 2
        elif hs >= 100:
            heat_level = 3
        elif hs >= 60:
            heat_level = 4
        else:
            heat_level = 5
        heat_class = f"heat-{heat_level}"
        t_zh = html.escape(e.get("title_zh") or e["title"])
        t_en = html.escape(e.get("title_en") or e["title"])
        brand = e.get("brand") or ""
        brand_domain = BRAND_DOMAINS.get(brand, brand) if brand else ""
        # 品牌胶囊
        if brand:
            brand_pill = f"""<span class="hot-brand-pill"><img src="{html.escape(brand_logo_url(brand))}" data-domain="{html.escape(brand_domain)}" data-try="0" alt="" loading="lazy" onerror="this.style.display='none'">{html.escape(brand)}</span>"""
        else:
            brand_pill = ""
        feed_id = "feed-" + hashlib.md5(e["link"].encode()).hexdigest()[:12]
        hot_html += f"""
      <div class="hot-item" data-feed-id="{feed_id}" onclick="scrollToFeed('{feed_id}')">
        <div class="hot-rank {medal_class}">{i+1}</div>
        <div class="hot-content">
          <div class="hot-title">
            <a href="{html.escape(e['link'])}" target="_blank" rel="noopener" class="hot-link" onclick="event.stopPropagation()">
              <span class="lang-zh">{t_zh}</span>
              <span class="lang-en" style="display:none">{t_en}</span>
            </a>
          </div>
          <div class="hot-meta">
            {brand_pill}
            <span class="hot-heat {heat_class}">
              <span class="lang-zh">{hs}°</span>
              <span class="lang-en" style="display:none">{hs}°</span>
            </span>
          </div>
        </div>
      </div>"""

    cat_count = defaultdict(int)
    for e in entries:
        cat_count[e["category"]] += 1
    cat_tags = "".join(
        f'<button class="tag-btn" data-filter="{html.escape(c)}">{html.escape(c)} ({n})</button>'
        for c, n in sorted(cat_count.items(), key=lambda x: -x[1])
    )

    today = now.date()
    # 本周周一
    week_start = today - timedelta(days=today.weekday())
    # 上周周一
    last_week_start = week_start - timedelta(days=7)
    groups = defaultdict(list)
    for e in entries:
        d = e["dt"].astimezone(timezone(timedelta(hours=8))).date()
        if d >= week_start:
            groups["本周"].append(e)
        elif d >= last_week_start:
            groups["上周"].append(e)
        else:
            groups["更早"].append(e)

    feed_sections = ""
    global_rank = 0
    for label in ["本周", "上周", "更早"]:
        items = groups[label]
        if not items:
            continue
        if label == "本周":
            day_title_zh = f"本周 {week_start.strftime('%m月%d日')} – {today.strftime('%m月%d日')}"
            day_title_en = f"This Week {week_start.strftime('%b %d')} – {today.strftime('%b %d')}"
        elif label == "上周":
            last_week_end = last_week_start + timedelta(days=6)
            day_title_zh = f"上周 {last_week_start.strftime('%m月%d日')} – {last_week_end.strftime('%m月%d日')}"
            day_title_en = f"Last Week {last_week_start.strftime('%b %d')} – {last_week_end.strftime('%b %d')}"
        else:
            day_title_zh = "更早内容"
            day_title_en = "Earlier"

        feed_sections += f'<div class="day-block">\n<div class="day-title"><span class="lang-zh">{day_title_zh}</span><span class="lang-en" style="display:none">{day_title_en}</span></div>\n'
        for e in items:
            time_str = e["dt"].astimezone(timezone(timedelta(hours=8))).strftime("%H:%M")
            heat = heat_score(global_rank, e["cost_flag"])
            global_rank += 1
            reason = e.get("reason") or default_reason(e["category"], e["cost_flag"])
            cost_badge = '<span class="cost-badge">成本相关</span>' if e["cost_flag"] else ""

            title_zh = e.get("title_zh") or e["title"]
            title_en = e.get("title_en") or e["title"]
            summary_zh = e.get("summary_zh") or e.get("summary") or ""
            summary_en = e.get("summary_en") or e.get("summary") or ""
            reason_zh = e.get("reason_zh") or reason
            reason_en = e.get("reason_en") or reason

            brand = e.get("brand") or ""
            brand_domain = BRAND_DOMAINS.get(brand, brand) if brand else ""
            # 热度等级
            if heat >= 200:
                heat_level = 1
            elif heat >= 150:
                heat_level = 2
            elif heat >= 100:
                heat_level = 3
            elif heat >= 60:
                heat_level = 4
            else:
                heat_level = 5
            heat_class = f"heat-{heat_level}"
            # 品牌胶囊（meta 行内）
            brand_pill = ""
            if brand:
                brand_pill = f"""<span class="feed-meta-brand"><img src="{html.escape(brand_logo_url(brand))}" data-domain="{html.escape(brand_domain)}" data-try="0" alt="" loading="lazy" onerror="this.style.display='none'"><span>{html.escape(brand)}</span></span>"""

            feed_item_id = "feed-" + hashlib.md5(e["link"].encode()).hexdigest()[:12]
            feed_sections += f"""
      <article class="feed-item" id="{feed_item_id}" data-cat="{html.escape(e['category'])}" data-brand="{html.escape(brand)}" data-title="{html.escape((title_zh + ' ' + title_en).lower())}" data-cost="{'1' if e['cost_flag'] else '0'}">
        <div class="feed-main">
        <div class="feed-meta">
          <span class="feed-time">{time_str}</span>
          {brand_pill}
          <span class="feed-source">{html.escape(e['source'])}</span>
          <span class="cat-tag" data-cat="{html.escape(e['category'])}">{html.escape(e['category'])}</span>
          {cost_badge}
          <span class="feed-heat {heat_class}">{heat}°</span>
          <button class="copy-btn" onclick="copyLink(event, this)" data-link="{html.escape(e['link'])}" title="复制链接" aria-label="复制链接"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.5.5l2-2a5 5 0 0 0-7-7l-1.5 1.5"></path><path d="M14 11a5 5 0 0 0-7.5-.5l-2 2a5 5 0 0 0 7 7l1.5-1.5"></path></svg></button>
        </div>
        <div class="feed-title">
          <a href="{html.escape(e['link'])}" target="_blank" rel="noopener">
            <span class="lang-zh">{html.escape(title_zh)}</span>
            <span class="lang-en" style="display:none">{html.escape(title_en)}</span>
          </a>
        </div>
        <div class="feed-summary">
          <span class="lang-zh">{html.escape(summary_zh) or '（暂无摘要）'}</span>
          <span class="lang-en" style="display:none">{html.escape(summary_en) or '(No summary)'}</span>
        </div>
        <div class="feed-reason">
          <strong class="lang-zh">推荐理由：</strong><strong class="lang-en" style="display:none">Why it matters: </strong>
          <span class="lang-zh">{html.escape(reason_zh)}</span>
          <span class="lang-en" style="display:none">{html.escape(reason_en)}</span>
        </div>
        {f'<div class="feed-image-wrap"><img class="feed-image" src="{html.escape(e.get("image") or "")}" alt="" loading="lazy" onerror="this.parentElement.remove()"></div>' if e.get("image") else ""}
        </div><!-- /feed-main -->
      </article>"""
        feed_sections += "\n</div>\n"

    # ===== 情报明细表（表格视图） =====
    table_rows_html = ""
    for idx, e in enumerate(entries):
        t_zh = e.get("title_zh") or e["title"]
        t_en = e.get("title_en") or e["title"]
        s_zh = e.get("summary_zh") or e.get("summary") or ""
        s_en = e.get("summary_en") or e.get("summary") or ""
        t_brand = e.get("brand") or ""
        t_time = e["dt"].astimezone(timezone(timedelta(hours=8))).strftime("%m-%d %H:%M")
        t_heat = heat_score(idx, e["cost_flag"])
        if t_heat >= 200:
            t_heat_level = 1
        elif t_heat >= 150:
            t_heat_level = 2
        elif t_heat >= 100:
            t_heat_level = 3
        elif t_heat >= 60:
            t_heat_level = 4
        else:
            t_heat_level = 5
        t_cost = '<span class="cost-badge">成本相关</span>' if e["cost_flag"] else ""
        table_rows_html += f"""
        <tr class="intel-row" data-cat="{html.escape(e['category'])}" data-cost="{'1' if e['cost_flag'] else '0'}" data-brand="{html.escape(t_brand)}" data-title="{html.escape((t_zh + ' ' + t_en).lower())}">
          <td class="intel-time">{t_time}</td>
          <td class="intel-cat"><span class="cat-tag" data-cat="{html.escape(e['category'])}">{html.escape(e['category'])}</span>{t_cost}</td>
          <td class="intel-main">
            <a class="intel-title-link" href="{html.escape(e['link'])}" target="_blank" rel="noopener">
              <span class="lang-zh">{html.escape(t_zh)}</span>
              <span class="lang-en" style="display:none">{html.escape(t_en)}</span>
            </a>
            <div class="intel-summary">
              <span class="lang-zh">{html.escape(s_zh)}</span>
              <span class="lang-en" style="display:none">{html.escape(s_en)}</span>
            </div>
          </td>
          <td class="intel-brand">{html.escape(t_brand) if t_brand else '—'}</td>
          <td class="intel-source">{html.escape(e['source'])}</td>
          <td class="intel-heat"><span class="feed-heat heat-{t_heat_level}">{t_heat}°</span></td>
        </tr>"""

    category_options_html = "".join(
        f'<option value="{html.escape(c)}">{html.escape(c)}</option>'
        for c, n in sorted(cat_count.items(), key=lambda x: -x[1])
    )
    brand_options_html = "".join(
        f'<option value="{html.escape(b)}">{html.escape(b)} ({n})</option>'
        for b, n in sorted(brand_counts.items(), key=lambda x: -x[1])
    )

    cost_count = sum(1 for e in entries if e["cost_flag"])

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>PC HOT — 笔记本电脑行业动态（OEM / ODM / AI PC）</title>
  <style>
    :root {{
      --bg: #f0f2f5;
      --card: #ffffff;
      --text: #111827;
      --text2: #4b5563;
      --muted: #9ca3af;
      --border: #e5e7eb;
      --accent: #3b82f6;
      --accent-soft: #eff6ff;
      --hot: #ef4444;
      --cost: #d97706;
      --cost-bg: #fffbeb;
      --shadow: 0 1px 2px rgba(15,23,42,.04);
      --shadow-hover: 0 6px 16px -4px rgba(15,23,42,.10);
      --radius: 8px;
      --font-sans: "Microsoft YaHei UI", "Microsoft YaHei", "PingFang SC", "Hiragino Sans GB", "Noto Sans SC", "Segoe UI", system-ui, -apple-system, sans-serif;
      --font-mono: ui-monospace, SFMono-Regular, "Cascadia Mono", Consolas, "Liberation Mono", monospace;
      /* Heat levels */
      --heat-1: #f87171;
      --heat-2: #fb923c;
      --heat-3: #fbbf24;
      --heat-4: #60a5fa;
      --heat-5: #94a3b8;
      /* Category colors */
      --cat-ai: #8b5cf6;
      --cat-oem: #3b82f6;
      --cat-odm: #06b6d4;
      --cat-cost: #f59e0b;
      --cat-market: #10b981;
      --cat-product: #ec4899;
      --cat-misc: #64748b;
      /* Medal colors */
      --gold: #f59e0b;
      --silver: #94a3b8;
      --bronze: #d97706;
    }}
    [data-theme="dark"] {{
      --bg: #0f172a;
      --card: #1e293b;
      --text: #f1f5f9;
      --text2: #cbd5e1;
      --muted: #64748b;
      --border: #334155;
      --accent: #60a5fa;
      --accent-soft: #1e3a5f;
      --hot: #f87171;
      --cost: #fbbf24;
      --cost-bg: #422006;
      --shadow: 0 1px 2px rgba(0,0,0,.3);
      --shadow-hover: 0 6px 16px -4px rgba(0,0,0,.4);
      --heat-1: #fca5a5;
      --heat-2: #fdba74;
      --heat-3: #fcd34d;
      --heat-4: #93c5fd;
      --heat-5: #64748b;
      --cat-ai: #a78bfa;
      --cat-oem: #60a5fa;
      --cat-odm: #22d3ee;
      --cat-cost: #fbbf24;
      --cat-market: #34d399;
      --cat-product: #f472b6;
      --cat-misc: #94a3b8;
      --gold: #fbbf24;
      --silver: #cbd5e1;
      --bronze: #f59e0b;
    }}
    [data-theme="dark"] header {{ background: #111827; }}
    [data-theme="dark"] .feed-reason {{
      background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    }}
    [data-theme="dark"] .stats {{ background: var(--accent-soft); color: #93c5fd; }}
    [data-theme="dark"] .hot-item:hover {{ background: #334155; }}
    [data-theme="dark"] .tag-btn:hover {{ border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }}
    [data-theme="dark"] .hot-brand-default {{ background: #334155; color: #64748b; }}
    [data-theme="dark"] .brand-logo {{ background: #334155; }}
    [data-theme="dark"] .feed-image {{ border-color: #334155; }}
    [data-theme="dark"] .back-today-btn:hover {{ background: var(--accent-soft); }}
    [data-theme="dark"] .no-data {{ color: #64748b; }}
    * {{ margin:0; padding:0; box-sizing:border-box; }}
    body {{
      font-family: var(--font-sans);
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
      text-rendering: optimizeLegibility;
      background: var(--bg);
      color: var(--text);
      line-height: 1.6;
      min-height: 100vh;
    }}
    a {{ color: inherit; text-decoration: none; transition: color .15s; }}
    a:hover {{ color: var(--accent); }}

    /* Header */
    header {{
      background: var(--card);
      border-bottom: 1px solid var(--border);
      position: sticky; top: 0; z-index: 50;
    }}
    .header-inner {{
      max-width: 1400px; margin: 0 auto; padding: 0 20px; height: 48px;
      display: flex; align-items: center; justify-content: space-between; gap: 16px;
    }}
    .brand {{
      display: flex; align-items: center; gap: 10px; min-width: 0;
    }}
    .brand-mark {{
      width: 24px; height: 24px; border-radius: 6px; flex-shrink: 0;
      background: var(--accent); color: #fff;
      display: flex; align-items: center; justify-content: center;
    }}
    .brand-mark svg {{ width: 15px; height: 15px; }}
    .pc-name {{
      font-weight: 700; font-size: 15px; letter-spacing: -0.02em; color: var(--text);
      white-space: nowrap;
    }}
    .brand-badge {{
      font-size: 11px; font-weight: 600; letter-spacing: .04em;
      font-family: var(--font-mono);
      color: var(--text2); background: var(--bg);
      border: 1px solid var(--border); border-radius: 4px;
      padding: 2px 6px; white-space: nowrap;
    }}
    .brand-divider {{
      width: 1px; height: 16px; background: var(--border); flex-shrink: 0;
    }}
    .sync-meta {{
      display: inline-flex; align-items: center; gap: 6px;
      font-size: 12px; color: var(--text2); white-space: nowrap;
      font-family: var(--font-mono);
    }}
    .sync-icon {{ width: 14px; height: 14px; flex-shrink: 0; opacity: .75; }}
    .header-actions {{
      display: flex; align-items: center; gap: 10px; flex: 1; justify-content: flex-end;
      min-width: 0;
    }}
    .search-box {{ flex: 1; max-width: 300px; }}
    .search-box input {{
      width: 100%; padding: 7px 10px 7px 32px;
      border: 1px solid var(--border); border-radius: 6px;
      font-size: 13px; outline: none; background-color: var(--bg); color: var(--text);
      transition: border-color .15s, box-shadow .15s;
      background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='15' height='15' fill='none' stroke='%2364748b' stroke-width='1.8' viewBox='0 0 24 24'%3E%3Ccircle cx='11' cy='11' r='7'/%3E%3Cpath d='M20 20l-4-4' stroke-linecap='round'/%3E%3C/svg%3E");
      background-repeat: no-repeat; background-position: 10px center;
    }}
    .search-box input::placeholder {{ color: var(--muted); }}
    .search-box input:focus {{
      border-color: var(--accent);
      box-shadow: 0 0 0 3px rgba(59,130,246,.15);
    }}
    .lang-toggle {{
      display: inline-flex; align-items: center; gap: 2px;
      background: var(--bg); border: 1px solid var(--border);
      border-radius: 6px; padding: 2px; flex-shrink: 0;
    }}
    .lang-toggle button {{
      background: transparent; border: none; color: var(--text2);
      padding: 4px 10px; font-size: 12px; font-weight: 600;
      cursor: pointer; transition: all .15s; border-radius: 4px;
    }}
    .lang-toggle button.active {{
      background: var(--card); color: var(--text);
      box-shadow: 0 1px 2px rgba(0,0,0,.08);
    }}
    .lang-toggle button:hover:not(.active) {{ color: var(--text); }}
    [data-theme="dark"] .lang-toggle button.active {{ background: #334155; }}
    .theme-toggle {{
      width: 32px; height: 32px; border-radius: 6px; flex-shrink: 0;
      background: var(--bg); border: 1px solid var(--border);
      color: var(--text2); cursor: pointer; font-size: 15px;
      display: flex; align-items: center; justify-content: center;
      transition: all .15s;
    }}
    .theme-toggle:hover {{ border-color: var(--accent); color: var(--accent); }}
    .theme-toggle svg {{ width: 16px; height: 16px; }}
    .top-nav {{
      border-top: 1px solid var(--border);
      background: var(--card);
    }}
    .top-nav-inner {{
      max-width: 1400px; margin: 0 auto; padding: 0 20px;
      display: flex; align-items: center; gap: 4px; overflow-x: auto;
    }}
    .top-nav-link {{
      padding: 9px 12px; font-size: 12px; font-weight: 500;
      color: var(--text2); border-bottom: 2px solid transparent;
      white-space: nowrap; cursor: pointer; transition: color .15s, border-color .15s;
    }}
    .top-nav-link:hover {{ color: var(--text); }}
    .top-nav-link.active {{
      color: var(--accent); font-weight: 600; border-bottom-color: var(--accent);
    }}
    #overview, #hotSection, #latestSection, #insightCard {{ scroll-margin-top: 100px; }}

    main {{ max-width: 1400px; margin: 0 auto; padding: 24px 20px 60px; }}
    .layout {{ display: flex; gap: 24px; align-items: flex-start; }}
    .sidebar {{ width: 200px; flex-shrink: 0; position: sticky; top: 100px; }}
    .sidebar-right {{ width: 260px; }}
    .sidebar-section {{ background: var(--card); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; box-shadow: var(--shadow); margin-bottom: 16px; }}
    .sidebar-title {{ font-size: 13px; font-weight: 700; color: var(--text2); margin-bottom: 12px; text-transform: uppercase; letter-spacing: .04em; }}
    .sidebar-empty {{ font-size: 13px; color: var(--muted); text-align: center; padding: 16px 0; }}
    .time-filters {{ display: flex; flex-direction: column; gap: 6px; }}
    .time-btn {{ background: transparent; border: 1px solid var(--border); padding: 9px 14px; border-radius: 8px; font-size: 13px; cursor: pointer; color: var(--text2); text-align: left; transition: all .15s; font-weight: 500; }}
    .time-btn:hover {{ border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }}
    .time-btn.active {{ background: var(--accent); color: #fff; border-color: var(--accent); box-shadow: 0 2px 8px rgba(59,130,246,.3); }}
    .cat-filters {{ display: flex; flex-direction: column; gap: 4px; }}
    .cat-filters .tag-btn {{
      width: 100%; justify-content: space-between; display: flex;
      padding: 7px 12px; font-size: 13px;
    }}
    .content {{ flex: 1; min-width: 0; }}
    .no-data {{ text-align: center; padding: 48px 20px; color: var(--muted); font-size: 14px; }}

    /* ===== Bento Grid 首屏 ===== */
    .bento-top {{
      display: grid;
      grid-template-columns: 2fr 1fr;
      gap: 16px;
      margin-bottom: 24px;
    }}
    .bento-top .briefing-card {{ margin-bottom: 0; }}
    .bento-stats {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 18px 20px;
      box-shadow: var(--shadow);
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 12px;
    }}
    .bento-stats h3 {{
      font-size: 13px; font-weight: 700; color: var(--text2);
      text-transform: uppercase; letter-spacing: .04em;
      margin-bottom: 4px;
    }}
    .stat-row {{
      display: flex; align-items: center; justify-content: space-between;
      font-size: 14px;
    }}
    .stat-label {{ color: var(--text2); }}
    .stat-value {{ font-weight: 700; color: var(--text); font-size: 18px; }}
    .stat-value.accent {{ color: var(--accent); }}
    .stat-value.hot {{ color: var(--hot); }}
    .stat-bar {{
      height: 4px; border-radius: 2px; background: #e2e8f0;
      overflow: hidden; margin-top: 4px;
    }}
    [data-theme="dark"] .stat-bar {{ background: #334155; }}
    .stat-bar-fill {{
      height: 100%; border-radius: 2px;
      background: linear-gradient(90deg, #3b82f6, #8b5cf6);
    }}
    .bento-hot {{
      margin-bottom: 28px;
    }}
    .hot-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 8px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 12px;
      box-shadow: var(--shadow);
    }}

    /* ===== 品牌热度榜 ===== */
    .brand-rank-list {{ display: flex; flex-direction: column; gap: 10px; }}
    .brand-rank-item {{
      display: flex; align-items: center; gap: 10px;
    }}
    .brand-rank-num {{
      width: 18px; text-align: center; font-size: 12px;
      font-weight: 700; color: var(--muted); flex-shrink: 0;
    }}
    .brand-rank-num.brand-rank-top {{ color: var(--hot); font-size: 13px; }}
    .brand-rank-avatar {{
      width: 28px; height: 28px; border-radius: 50%; flex-shrink: 0;
      background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
      display: flex; align-items: center; justify-content: center;
      overflow: hidden; border: 1.5px solid #fff;
      box-shadow: 0 1px 4px rgba(0,0,0,.1);
    }}
    .brand-rank-avatar img {{
      width: 20px; height: 20px; object-fit: contain;
      background: #fff; padding: 2px; border-radius: 50%;
    }}
    .brand-rank-initial {{
      color: #fff; font-weight: 700; font-size: 12px;
      display: none; align-items: center; justify-content: center;
      width: 100%; height: 100%;
    }}
    .brand-rank-info {{ flex: 1; min-width: 0; }}
    .brand-rank-name {{
      font-size: 13px; font-weight: 600; color: var(--text);
      margin-bottom: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .brand-rank-bar {{
      height: 4px; border-radius: 2px; background: #e2e8f0;
      overflow: hidden;
    }}
    .brand-rank-bar-fill {{
      height: 100%; border-radius: 2px;
      background: linear-gradient(90deg, #667eea, #764ba2);
    }}
    .brand-rank-count {{
      font-size: 12px; font-weight: 600; color: var(--muted);
      flex-shrink: 0; min-width: 18px; text-align: right;
    }}

    /* ===== 分类占比统计 ===== */
    .cat-stat-list {{ display: flex; flex-direction: column; gap: 10px; }}
    .cat-stat-item {{ cursor: pointer; }}
    .cat-stat-label {{
      display: flex; align-items: center; gap: 6px;
      font-size: 13px; margin-bottom: 4px;
    }}
    .cat-stat-dot {{
      width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0;
    }}
    .cat-stat-label span:nth-child(2) {{ flex: 1; color: var(--text2); }}
    .cat-stat-num {{ color: var(--muted); font-weight: 600; font-size: 12px; }}
    .cat-stat-bar {{
      height: 6px; border-radius: 3px; background: #e2e8f0; overflow: hidden;
    }}
    .cat-stat-bar-fill {{ height: 100%; border-radius: 3px; transition: width .3s; }}
    .cat-stat-item:hover .cat-stat-bar-fill {{ opacity: .8; }}

    /* ===== 股价卡片 ===== */
    .stock-card {{
      background: linear-gradient(135deg, #f0f9ff 0%, #e0f2fe 100%);
      border: 1px solid #bae6fd;
    }}
    [data-theme="dark"] .stock-card {{
      background: linear-gradient(135deg, #0c4a6e 0%, #075985 100%);
      border-color: #0369a1;
    }}
    .stock-header {{
      display: flex; justify-content: space-between; align-items: flex-start;
      margin-bottom: 8px;
    }}
    .stock-title {{ display: flex; flex-direction: column; }}
    .stock-name {{ font-weight: 700; font-size: 16px; color: var(--text); }}
    .stock-symbol {{ font-size: 11px; color: var(--muted); }}
    .stock-currency {{ font-size: 11px; color: var(--muted); }}
    .stock-price-row {{
      display: flex; align-items: baseline; gap: 10px; margin-bottom: 4px;
    }}
    .stock-price {{ font-size: 24px; font-weight: 700; color: var(--text); line-height: 1; }}
    .stock-change {{ font-size: 13px; font-weight: 600; padding: 2px 6px; border-radius: 4px; }}
    .stock-up {{ color: #dc2626; background: #fee2e2; }}
    .stock-down {{ color: #16a34a; background: #dcfce7; }}
    [data-theme="dark"] .stock-up {{ color: #fca5a5; background: rgba(220,38,38,.2); }}
    [data-theme="dark"] .stock-down {{ color: #86efac; background: rgba(22,163,74,.2); }}
    .stock-time {{ font-size: 11px; color: var(--muted); }}

    /* ===== AI 每日简报 ===== */
    .briefing-card {{
      background: linear-gradient(135deg, #f0f9ff 0%, #f5f3ff 50%, #fdf4ff 100%);
      border: 1px solid #c7d2fe;
      border-radius: var(--radius);
      padding: 20px 24px;
      margin-bottom: 24px;
      box-shadow: var(--shadow);
    }}
    [data-theme="dark"] .briefing-card {{
      background: linear-gradient(135deg, #0c4a6e 0%, #1e1b4b 50%, #4a044e 100%);
      border-color: #4338ca;
    }}
    .briefing-header {{
      display: flex; align-items: center; gap: 10px;
      margin-bottom: 12px;
    }}
    .briefing-icon {{
      width: 20px; height: 20px; display: inline-flex;
      align-items: center; justify-content: center;
      color: var(--accent); flex-shrink: 0;
    }}
    .briefing-icon svg {{ width: 20px; height: 20px; }}
    .briefing-title {{
      font-size: 16px; font-weight: 700; color: var(--text);
    }}
    .briefing-badge {{
      margin-left: auto;
      background: linear-gradient(135deg, #667eea, #764ba2);
      color: #fff;
      font-size: 11px;
      padding: 3px 10px;
      border-radius: 999px;
      font-weight: 600;
    }}
    .briefing-summary {{
      font-size: 14px;
      line-height: 1.7;
      color: var(--text2);
      margin-bottom: 12px;
    }}
    .briefing-highlights {{
      list-style: none;
      padding: 0;
      margin: 0;
      display: flex;
      flex-direction: column;
      gap: 6px;
    }}
    .briefing-highlights li {{
      font-size: 13px;
      padding-left: 18px;
      position: relative;
      color: var(--text2);
    }}
    .briefing-highlights li::before {{
      content: "";
      position: absolute;
      left: 2px; top: .62em;
      width: 5px; height: 5px; border-radius: 50%;
      background: var(--accent);
    }}

    /* ===== 价格雷达 ===== */
    .price-radar-meta {{
      display: flex; justify-content: space-between;
      font-size: 12px; color: var(--muted);
      margin-bottom: 10px;
    }}
    .price-radar-list {{ display: flex; flex-direction: column; gap: 8px; }}
    .price-radar-item {{
      display: flex; align-items: center; gap: 8px;
    }}
    .price-radar-name {{
      font-size: 13px; font-weight: 600; color: var(--text2);
      width: 52px; flex-shrink: 0;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .price-radar-bar {{
      flex: 1; height: 6px; border-radius: 3px;
      background: #fecaca; overflow: hidden;
    }}
    [data-theme="dark"] .price-radar-bar {{ background: #450a0a; }}
    .price-radar-bar-fill {{
      height: 100%; border-radius: 3px;
      background: linear-gradient(90deg, #f87171, #ef4444);
    }}
    .price-radar-count {{
      font-size: 12px; font-weight: 700; color: #dc2626;
      min-width: 20px; text-align: right;
    }}

    /* ===== 右栏分栏卡片 ===== */
    .insight-card {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: var(--radius); box-shadow: var(--shadow);
      margin-bottom: 16px; overflow: hidden;
    }}
    .insight-tabs {{
      display: flex; align-items: stretch; gap: 2px;
      padding: 0 8px; border-bottom: 1px solid var(--border);
      overflow-x: auto;
    }}
    .insight-tab {{
      flex: 1; background: transparent; border: none;
      border-bottom: 2px solid transparent; margin-bottom: -1px;
      padding: 10px 4px 8px; font-size: 12px; font-weight: 500;
      color: var(--text2); cursor: pointer; white-space: nowrap;
      text-align: center; transition: color .15s, border-color .15s;
    }}
    .insight-tab:hover {{ color: var(--text); }}
    .insight-tab.active {{
      color: var(--accent); font-weight: 700; border-bottom-color: var(--accent);
    }}
    .insight-pane {{ display: none; padding: 14px 16px; }}
    .insight-pane.active {{ display: block; }}
    .pane-meta {{
      font-size: 11px; color: var(--muted); text-align: right;
      margin-bottom: 8px;
    }}

    /* ===== 竞品动态对比 ===== */
    .sidebar-subtitle {{
      font-size: 11px;
      font-weight: 500;
      color: var(--muted);
      margin-left: auto;
      text-transform: none;
      letter-spacing: 0;
    }}
    .comp-list {{ display: flex; flex-direction: column; gap: 12px; }}
    .comp-item {{
      padding-bottom: 10px;
      border-bottom: 1px solid var(--border);
    }}
    .comp-item:last-child {{ border-bottom: none; padding-bottom: 0; }}
    .comp-brand-row {{
      display: flex; align-items: center; gap: 8px;
      margin-bottom: 6px;
    }}
    .comp-avatar {{
      width: 24px; height: 24px; border-radius: 50%;
      background: linear-gradient(135deg, #667eea, #764ba2);
      display: flex; align-items: center; justify-content: center;
      overflow: hidden; border: 1.5px solid #fff;
      flex-shrink: 0;
      box-shadow: 0 1px 3px rgba(0,0,0,.1);
    }}
    .comp-avatar img {{
      width: 18px; height: 18px; object-fit: contain;
      background: #fff; padding: 2px; border-radius: 50%;
    }}
    .comp-avatar-init {{
      color: #fff; font-weight: 700; font-size: 11px;
      display: none; align-items: center; justify-content: center;
      width: 100%; height: 100%;
    }}
    .comp-name {{
      font-size: 13px; font-weight: 600; color: var(--text);
      flex: 1; min-width: 0;
      white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .comp-count {{
      font-size: 13px; font-weight: 700; color: var(--accent);
    }}
    .comp-bar-row {{ margin-bottom: 6px; }}
    .comp-bar {{
      height: 4px; border-radius: 2px;
      background: #e2e8f0; overflow: hidden;
    }}
    [data-theme="dark"] .comp-bar {{ background: #334155; }}
    .comp-bar-fill {{
      height: 100%; border-radius: 2px;
      background: linear-gradient(90deg, #3b82f6, #8b5cf6);
      transition: width .3s;
    }}
    .comp-trend-row {{
      display: flex; align-items: flex-end;
      gap: 2px; height: 28px;
    }}
    .comp-trend-bar {{
      flex: 1;
      background: linear-gradient(180deg, #60a5fa, #3b82f6);
      border-radius: 1px;
      min-height: 3px;
      opacity: .7;
      transition: all .2s;
    }}
    .comp-trend-bar:hover {{ opacity: 1; }}

    .section-header {{
      display: flex; align-items: baseline; justify-content: space-between;
      margin-bottom: 14px;
    }}
    .section-header h2 {{
      font-size: 18px; font-weight: 700; letter-spacing: 0;
    }}
    .section-header .date {{ font-size: 13px; color: var(--muted); }}
    .back-today-btn {{
      background: transparent; border: 1px solid var(--border);
      padding: 6px 14px; border-radius: 8px;
      font-size: 13px; cursor: pointer; color: var(--text2);
      transition: all .15s; font-weight: 500;
    }}
    .back-today-btn:hover {{
      border-color: var(--accent); color: var(--accent);
      background: var(--accent-soft);
    }}

    /* Tags */
    .tags {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 20px; }}
    .tag-btn {{
      background: var(--card); border: 1px solid var(--border);
      padding: 6px 14px; border-radius: 999px; font-size: 13px;
      cursor: pointer; color: var(--text2); transition: all .15s;
      font-weight: 500;
    }}
    .tag-btn:hover {{ border-color: var(--accent); color: var(--accent); }}
    .tag-btn.active {{
      background: var(--accent); color: #fff; border-color: var(--accent);
      box-shadow: 0 2px 8px rgba(59,130,246,.3);
    }}
    .tag-btn.cost-filter {{ border-color: #fcd34d; color: var(--cost); }}
    .tag-btn.cost-filter.active {{
      background: var(--cost); color: #fff; border-color: var(--cost);
      box-shadow: 0 2px 8px rgba(217,119,6,.3);
    }}

    /* Hot list (Bento Grid style) */
    .hot-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 6px;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 10px;
      box-shadow: var(--shadow);
      margin-bottom: 28px;
    }}
    .hot-item {{
      display: flex; align-items: flex-start; gap: 10px;
      padding: 10px 12px; transition: all .15s;
      cursor: pointer; border-radius: 10px;
      background: transparent;
      border: 1px solid transparent;
    }}
    .hot-item:hover {{
      background: #f1f5f9;
      border-color: #e2e8f0;
    }}
    [data-theme="dark"] .hot-item:hover {{
      background: #334155;
      border-color: #475569;
    }}
    .hot-rank {{
      font-weight: 700; font-size: 16px; color: var(--muted);
      min-width: 22px; text-align: center; font-variant-numeric: tabular-nums;
      padding-top: 2px; flex-shrink: 0;
    }}
    .hot-rank.medal-gold {{
      color: var(--gold);
      text-shadow: 0 1px 2px rgba(245,158,11,.25);
    }}
    .hot-rank.medal-silver {{ color: var(--silver); }}
    .hot-rank.medal-bronze {{ color: var(--bronze); }}
    .hot-content {{ flex: 1; min-width: 0; }}
    .hot-title {{ font-size: 14px; font-weight: 600; line-height: 1.45; }}
    .hot-link {{ color: inherit; text-decoration: none; display: block; }}
    .hot-link:hover {{ color: var(--accent); }}
    .hot-meta {{
      display: flex; align-items: center; gap: 6px;
      margin-top: 4px; font-size: 11px; color: var(--muted);
      flex-wrap: wrap;
    }}
    .hot-brand-pill {{
      display: inline-flex; align-items: center; gap: 4px;
      padding: 1px 7px; border-radius: 999px;
      background: var(--accent-soft);
      color: var(--accent);
      font-weight: 600; font-size: 11px;
      line-height: 1.5;
    }}
    .hot-brand-pill img {{
      width: 12px; height: 12px; border-radius: 50%;
      object-fit: contain; background: #fff;
    }}
    .hot-heat {{
      font-size: 11px; font-weight: 700;
      white-space: nowrap;
    }}
    .hot-heat.heat-1 {{ color: var(--heat-1); }}
    .hot-heat.heat-2 {{ color: var(--heat-2); }}
    .hot-heat.heat-3 {{ color: var(--heat-3); }}
    .hot-heat.heat-4 {{ color: var(--heat-4); }}
    .hot-heat.heat-5 {{ color: var(--heat-5); }}

    .stats {{ display: none; }}

    /* Day blocks */
    .day-block {{ margin-bottom: 32px; }}
    .day-title {{
      font-size: 16px; font-weight: 700; margin-bottom: 14px;
      padding-bottom: 8px; border-bottom: 2px solid var(--border);
      letter-spacing: 0;
    }}

    /* Feed cards */
    .feed-item {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: var(--radius); padding: 16px 18px; margin-bottom: 12px;
      box-shadow: var(--shadow); transition: all .2s;
    }}
    .feed-item:hover {{
      border-color: #c7d2fe;
      box-shadow: var(--shadow-hover);
    }}
    .feed-item.hidden {{ display: none; }}
    .feed-item.highlight-flash {{
      animation: highlightFlash 1.5s ease-out;
    }}
    @keyframes highlightFlash {{
      0%   {{ box-shadow: 0 0 0 0 rgba(59,130,246,.5); border-color: #3b82f6; }}
      50%  {{ box-shadow: 0 0 0 8px rgba(59,130,246,0); border-color: #3b82f6; }}
      100% {{ box-shadow: 0 0 0 0 rgba(59,130,246,0); }}
    }}
    .feed-main {{ width: 100%; }}
    .feed-meta {{
      display: flex; align-items: center; gap: 8px;
      font-size: 13px; color: var(--muted); margin-bottom: 10px; flex-wrap: wrap;
    }}
    .feed-meta-brand {{
      display: inline-flex; align-items: center; gap: 5px;
      padding: 2px 8px 2px 4px;
      background: var(--accent-soft);
      border-radius: 999px;
    }}
    .feed-meta-brand img {{
      width: 16px; height: 16px; border-radius: 50%;
      object-fit: contain; background: #fff;
    }}
    .feed-meta-brand span {{
      font-size: 12px; font-weight: 600; color: var(--accent);
    }}
    .feed-time {{ font-variant-numeric: tabular-nums; font-weight: 500; }}
    .feed-source {{ color: var(--accent); font-weight: 600; }}
    .cat-tag {{
      padding: 2px 9px; border-radius: 6px; font-size: 12px; font-weight: 500;
    }}
    .cat-tag[data-cat="AI与芯片"] {{ background: #f3e8ff; color: var(--cat-ai); }}
    .cat-tag[data-cat="OEM品牌"] {{ background: #eff6ff; color: var(--cat-oem); }}
    .cat-tag[data-cat="ODM代工"] {{ background: #ecfeff; color: var(--cat-odm); }}
    .cat-tag[data-cat="成本价格"] {{ background: #fffbeb; color: var(--cat-cost); }}
    .cat-tag[data-cat="市场出货"] {{ background: #ecfdf5; color: var(--cat-market); }}
    .cat-tag[data-cat="产品发布"] {{ background: #fdf2f8; color: var(--cat-product); }}
    .cat-tag[data-cat="综合"] {{ background: #f1f5f9; color: var(--cat-misc); }}
    [data-theme="dark"] .cat-tag[data-cat="AI与芯片"] {{ background: rgba(139,92,246,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="OEM品牌"] {{ background: rgba(59,130,246,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="ODM代工"] {{ background: rgba(6,182,212,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="成本价格"] {{ background: rgba(245,158,11,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="市场出货"] {{ background: rgba(16,185,129,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="产品发布"] {{ background: rgba(236,72,153,.15); }}
    [data-theme="dark"] .cat-tag[data-cat="综合"] {{ background: rgba(100,116,139,.15); }}
    .cost-badge {{
      background: var(--cost-bg); color: var(--cost);
      padding: 2px 9px; border-radius: 6px; font-size: 12px; font-weight: 600;
    }}
    .feed-heat {{ margin-left: auto; font-weight: 700; font-size: 13px; }}
    .feed-heat.heat-1 {{ color: var(--heat-1); }}
    .feed-heat.heat-2 {{ color: var(--heat-2); }}
    .feed-heat.heat-3 {{ color: var(--heat-3); }}
    .feed-heat.heat-4 {{ color: var(--heat-4); }}
    .feed-heat.heat-5 {{ color: var(--heat-5); }}
    .copy-btn {{
      background: transparent; border: none; cursor: pointer;
      width: 24px; height: 24px; padding: 0; border-radius: 4px;
      display: inline-flex; align-items: center; justify-content: center;
      color: inherit; opacity: .5; transition: all .15s; margin-left: 4px;
    }}
    .copy-btn svg {{ width: 14px; height: 14px; }}
    .copy-btn:hover {{ opacity: 1; background: var(--accent-soft); }}
    .copy-btn.copied {{ opacity: 1; color: #10b981; }}
    .feed-title {{
      font-size: 16px; font-weight: 700; margin-bottom: 8px;
      line-height: 1.45; letter-spacing: 0;
    }}
    .feed-summary {{
      font-size: 14px; color: var(--text2); margin-bottom: 10px; line-height: 1.55;
    }}
    .feed-image-wrap {{
      margin-top: 10px;
      aspect-ratio: 16 / 9;
      overflow: hidden;
      border-radius: 10px;
      border: 1px solid var(--border);
    }}
    .feed-image {{
      width: 100%; height: 100%; object-fit: cover;
    }}
    .feed-reason {{
      font-size: 13px; color: var(--text2);
      font-style: italic;
      border-left: 3px solid var(--accent);
      padding: 8px 14px;
      margin-top: 10px;
      background: transparent;
      opacity: .9;
    }}
    .feed-reason strong {{
      color: var(--accent);
      font-weight: 600;
      font-style: normal;
    }}

    footer {{
      max-width: 920px; margin: 0 auto; padding: 28px 20px;
      border-top: 1px solid var(--border); text-align: center;
      font-size: 13px; color: var(--muted);
    }}
    footer p {{ margin-bottom: 4px; }}
    footer strong {{ color: var(--text2); }}
    footer a {{ color: var(--muted); text-decoration: underline; text-underline-offset: 2px; }}
    footer a:hover {{ color: var(--accent); }}
    .footer-sources {{ font-size: 12px; line-height: 1.8; }}
    .footer-sources a {{ margin: 0 2px; }}
    .footer-links {{ margin-top: 8px; font-size: 13px; }}

    .back-to-top {{
      position: fixed; right: 24px; bottom: 24px;
      width: 44px; height: 44px; border-radius: 50%;
      background: var(--accent); color: #fff;
      border: none; cursor: pointer; font-size: 18px;
      box-shadow: 0 4px 16px rgba(59,130,246,.35);
      opacity: 0; visibility: hidden;
      transition: all .2s; z-index: 100;
    }}
    .back-to-top:hover {{
      transform: translateY(-2px);
      box-shadow: 0 6px 20px rgba(59,130,246,.45);
    }}
    .back-to-top.show {{ opacity: 1; visibility: visible; }}

    /* ===== 视觉细节：等宽数字 ===== */
    .stat-value, .brand-rank-count, .price-radar-count, .comp-count,
    .hot-rank, .hot-heat, .feed-heat, .feed-time, .intel-time,
    .intel-counter {{
      font-variant-numeric: tabular-nums;
    }}

    /* ===== 筛选工具栏 ===== */
    .filter-toolbar {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: var(--radius); box-shadow: var(--shadow);
      padding: 10px 14px; margin-bottom: 16px;
      display: flex; flex-wrap: wrap; align-items: center;
      justify-content: space-between; gap: 10px;
    }}
    .toolbar-left {{ display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }}
    .toolbar-field {{
      display: inline-flex; align-items: center; gap: 6px;
      font-size: 13px; color: var(--text2);
    }}
    .toolbar-field select {{
      background: var(--bg); color: var(--text); border: 1px solid var(--border);
      border-radius: 6px; padding: 5px 8px; font-size: 13px;
      cursor: pointer; outline: none; max-width: 150px;
    }}
    .toolbar-field select:focus {{ border-color: var(--accent); }}
    .toolbar-search {{
      display: inline-flex; align-items: center; gap: 6px;
      background: var(--bg); border: 1px solid var(--border);
      border-radius: 6px; padding: 5px 10px;
    }}
    .toolbar-search:focus-within {{ border-color: var(--accent); }}
    .toolbar-search-icon {{ width: 14px; height: 14px; opacity: .55; flex-shrink: 0; }}
    .toolbar-search input {{
      border: none; background: transparent; outline: none;
      color: var(--text); font-size: 13px; width: 150px;
    }}
    .toolbar-search input::placeholder {{ color: var(--muted); }}
    .toolbar-reset {{
      background: transparent; border: 1px solid var(--border);
      border-radius: 6px; padding: 5px 12px; font-size: 13px;
      color: var(--text2); cursor: pointer; transition: all .15s;
    }}
    .toolbar-reset:hover {{ border-color: var(--accent); color: var(--accent); }}
    .view-toggle {{
      display: inline-flex; background: var(--bg); border: 1px solid var(--border);
      border-radius: 6px; padding: 2px; gap: 2px;
    }}
    .view-btn {{
      border: none; background: transparent; color: var(--text2);
      padding: 5px 12px; border-radius: 4px; font-size: 13px;
      font-weight: 600; cursor: pointer;
    }}
    .view-btn.active {{
      background: var(--card); color: var(--text);
      box-shadow: 0 1px 2px rgba(0,0,0,.08);
    }}
    [data-theme="dark"] .view-btn.active {{ background: #334155; }}

    /* ===== 情报明细表 ===== */
    .intel-card {{
      background: var(--card); border: 1px solid var(--border);
      border-radius: var(--radius); box-shadow: var(--shadow);
      overflow: hidden; margin-bottom: 24px;
    }}
    .intel-card-head {{
      display: flex; align-items: center; justify-content: space-between;
      gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--border);
    }}
    .intel-card-title {{
      display: flex; align-items: center; gap: 8px;
      font-size: 16px; font-weight: 700;
    }}
    .intel-counter {{ font-size: 12px; color: var(--muted); }}
    .table-scroll {{ overflow-x: auto; }}
    .intel-table {{ width: 100%; border-collapse: collapse; min-width: 720px; }}
    .intel-table th {{
      text-align: left; font-size: 11px; font-weight: 600; color: var(--text2);
      text-transform: uppercase; letter-spacing: .03em;
      padding: 9px 12px; background: var(--bg);
      border-bottom: 1px solid var(--border); white-space: nowrap;
    }}
    .intel-table th:last-child, .intel-table td:last-child {{ text-align: right; }}
    .intel-table td {{
      padding: 10px 12px; border-bottom: 1px solid var(--border);
      font-size: 13px; vertical-align: top;
    }}
    .intel-row:last-child td {{ border-bottom: none; }}
    .intel-row:hover {{ background: var(--bg); }}
    .intel-row.hidden {{ display: none; }}
    .intel-time {{
      font-size: 12px; color: var(--muted);
      white-space: nowrap; font-variant-numeric: tabular-nums;
    }}
    .intel-cat {{ white-space: nowrap; }}
    .intel-cat .cat-tag, .intel-cat .cost-badge {{
      display: inline-block; margin: 0 4px 4px 0;
    }}
    .intel-title-link {{ font-weight: 600; color: var(--text); }}
    .intel-title-link:hover {{ color: var(--accent); }}
    .intel-summary {{ font-size: 12px; color: var(--text2); margin-top: 4px; line-height: 1.5; }}
    .intel-brand {{ white-space: nowrap; color: var(--text2); }}
    .intel-source {{ white-space: nowrap; color: var(--accent); font-size: 13px; }}
    .intel-heat {{ white-space: nowrap; }}

    @media (max-width: 1200px) {{
      .sidebar-right {{ display: none; }}
      main {{ max-width: 900px; }}
    }}
    @media (max-width: 900px) {{
      .sync-meta {{ display: none; }}
      .brand-divider {{ display: none; }}
    }}
    @media (max-width: 600px) {{
      main {{ max-width: 100%; padding: 16px 12px 40px; }}
      .header-inner {{ height: auto; flex-wrap: wrap; padding: 8px 12px; }}
      .brand-badge {{ display: none; }}
      .header-actions {{ flex-wrap: wrap; gap: 8px; }}
      .search-box {{ max-width: 100%; order: 3; width: 100%; flex: 1 1 100%; }}
      .top-nav-inner {{ padding: 0 12px; }}
      .bento-top {{ grid-template-columns: 1fr; }}
      .hot-grid {{ grid-template-columns: 1fr; }}
      .hot-item {{ padding: 10px 12px; }}
      .feed-item {{ padding: 14px; }}
      .layout {{ flex-direction: column; gap: 16px; }}
      .sidebar {{ width: 100%; position: static; }}
      .sidebar-right {{ display: none; }}
      .time-filters {{ flex-direction: row; flex-wrap: wrap; }}
      .time-btn {{ flex: 1; min-width: 80px; text-align: center; }}
      .cat-filters {{ flex-direction: row; flex-wrap: wrap; gap: 6px; }}
      .cat-filters .tag-btn {{
        width: auto; padding: 5px 12px; font-size: 13px;
        flex: 1; min-width: calc(33.33% - 4px);
      }}
      .feed-image-wrap {{ aspect-ratio: 16 / 10; }}
      .toolbar-left {{ width: 100%; }}
      .toolbar-search {{ flex: 1; }}
      .toolbar-search input {{ width: 100%; }}
      .back-to-top {{ right: 16px; bottom: 16px; width: 40px; height: 40px; }}
    }}
  </style>

</head>
<body>
  <header>
    <div class="header-inner">
      <div class="brand">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19V5"></path><path d="M4 19h16"></path><path d="M7 15l4-4 3 3 5-6"></path></svg>
        </span>
        <span class="pc-name">PC-HOT</span>
        <span class="brand-badge">LENOVO TEC</span>
        <span class="brand-divider" aria-hidden="true"></span>
        <span class="sync-meta">
          <svg class="sync-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="2"></rect><path d="M16 3v4M8 3v4M3 10h18"></path></svg>
          <span class="lang-zh">{now.strftime('%Y-%m-%d')} · 更新于 {now.strftime('%H:%M')} CST</span>
          <span class="lang-en" style="display:none">{now.strftime('%b %d, %Y')} · Synced {now.strftime('%H:%M')} CST</span>
        </span>
      </div>
      <div class="header-actions">
        <div class="search-box"><input type="text" id="searchInput" placeholder="搜索 OEM、ODM、新品发布..." oninput="syncSearch(this.value)" data-i18n-placeholder="search"></div>
        <div class="lang-toggle" role="group" aria-label="Language switch">
          <button type="button" id="btnEn" onclick="setLang('en')">EN</button>
          <button type="button" id="btnZh" class="active" onclick="setLang('zh')">中文</button>
        </div>
        <button id="themeToggle" class="theme-toggle" onclick="toggleTheme()" title="切换主题" aria-label="切换主题"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"></path></svg></button>
      </div>
    </div>
    <nav class="top-nav" aria-label="页面导航">
      <div class="top-nav-inner">
        <a href="#overview" class="top-nav-link active" data-nav="overview" data-i18n="navOverview">本周概览</a>
        <a href="#hotSection" class="top-nav-link" data-nav="hot" data-i18n="navHot">精选热榜</a>
        <a href="#latestSection" class="top-nav-link" data-nav="latest" data-i18n="navLatest">最新精选</a>
        <a href="#insightCard" class="top-nav-link" data-nav="insight" data-i18n="navInsight">情报面板</a>
      </div>
    </nav>
  </header>
  <main>
    <div class="layout">
    <!-- 左栏 -->
    <aside class="sidebar sidebar-left">
      <div class="sidebar-section">
        <h3 class="sidebar-title" data-i18n="timeRange">时间范围</h3>
        <div class="time-filters">
          <button class="time-btn active" data-range="today" data-i18n="today">本周</button>
          <button class="time-btn" data-range="7" data-i18n="lastWeek">近7天</button>
          <button class="time-btn" data-range="30" data-i18n="lastMonth">近30天</button>
          <button class="time-btn" data-range="0" data-i18n="allHistory">全部历史</button>
        </div>
      </div>
      <div class="sidebar-section">
        <h3 class="sidebar-title" data-i18n="categories">分类筛选</h3>
        <div class="cat-filters">
          <button class="tag-btn active" data-filter="all" data-i18n="all">全部</button>
          <button class="tag-btn cost-filter" data-filter="cost" data-i18n="costOnly">只看成本相关</button>
          {cat_tags}
        </div>
      </div>
    </aside>

    <!-- 中栏 -->
    <div class="content">
    <div id="todayView">
    <!-- Bento Top: 简报 + 指标卡 -->
    <div class="bento-top" id="overview">
      {briefing_html}
      <div class="bento-stats">
        <h3 data-i18n="todayOverview">今日概览</h3>
        <div class="stat-row">
          <span class="stat-label" data-i18n="totalNews">总新闻数</span>
          <span class="stat-value accent">{len(entries)}</span>
        </div>
        <div class="stat-bar"><div class="stat-bar-fill" style="width:100%"></div></div>
        <div class="stat-row">
          <span class="stat-label" data-i18n="costRelated">成本/价格相关</span>
          <span class="stat-value hot">{cost_count}</span>
        </div>
        <div class="stat-bar"><div class="stat-bar-fill" style="width:{int(cost_count/len(entries)*100) if entries else 0}%;background:linear-gradient(90deg,#f87171,#ef4444)"></div></div>
        <div class="stat-row">
          <span class="stat-label" data-i18n="sources">数据来源</span>
          <span class="stat-value">{len(set(e['source'] for e in entries))}</span>
        </div>
        <div class="stat-row">
          <span class="stat-label" data-i18n="aiEnhanced">AI 增强</span>
          <span class="stat-value" style="color:{'#10b981' if USE_OLLAMA else '#94a3b8'}">{'✓ 已启用' if USE_OLLAMA else '未启用'}</span>
        </div>
      </div>
    </div>
    <!-- 热榜双列网格 -->
    <div class="section-header" id="hotSection">
      <h2 data-i18n="hotTitle">精选热榜（笔记本 / AI PC）</h2>
      <span class="date">{now.strftime('%m月%d日')} · {weekday}</span>
    </div>
    <div class="hot-grid">{hot_html}</div>
    <div class="stats">
      本次聚合 <strong>{len(entries)}</strong> 条 · 其中成本/价格相关 <strong>{cost_count}</strong> 条 · 来自 {len(set(e['source'] for e in entries))} 个来源
      {' · 已用本地 Qwen 增强' if USE_OLLAMA else ''}
    </div>
    <div class="section-header" id="latestSection"><h2 data-i18n="latestTitle">最新精选</h2></div>
    <!-- 筛选工具栏 -->
    <div class="filter-toolbar" id="filterToolbar">
      <div class="toolbar-left">
        <label class="toolbar-field">
          <span data-i18n="categories">分类筛选</span>
          <select id="toolbarCategory">
            <option value="all">全部</option>
            <option value="cost">只看成本相关</option>
            {category_options_html}
          </select>
        </label>
        <label class="toolbar-field">
          <span data-i18n="filterBrand">品牌</span>
          <select id="toolbarBrand">
            <option value="all" data-i18n="allBrands">全部品牌</option>
            {brand_options_html}
          </select>
        </label>
        <div class="toolbar-search">
          <svg class="toolbar-search-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="M20 20l-4-4"></path></svg>
          <input type="search" id="tableSearchInput" placeholder="搜索标题..." oninput="syncSearch(this.value)" data-i18n-placeholder="search">
        </div>
        <button type="button" id="resetFiltersBtn" class="toolbar-reset" data-i18n="resetFilters">重置</button>
      </div>
      <div class="view-toggle" role="group">
        <button type="button" class="view-btn active" data-view="card" data-i18n="viewCard">卡片</button>
        <button type="button" class="view-btn" data-view="table" data-i18n="viewTable">表格</button>
      </div>
    </div>
    <div class="feed-sections" id="feedSections">{feed_sections}</div>
    <!-- 表格视图 -->
    <div class="intel-card" id="tableView" style="display:none">
      <div class="intel-card-head">
        <div class="intel-card-title"><span>▤</span><span data-i18n="tableTitle">情报明细表</span></div>
        <span class="intel-counter" id="tableCounter"></span>
      </div>
      <div class="table-scroll">
        <table class="intel-table">
          <thead>
            <tr>
              <th data-i18n="colTime">时间</th>
              <th data-i18n="colCategory">分类</th>
              <th data-i18n="colTitle">标题与摘要</th>
              <th data-i18n="colBrand">品牌</th>
              <th data-i18n="colSource">来源</th>
              <th data-i18n="colHeat">热度</th>
            </tr>
          </thead>
          <tbody id="intelTableBody">{table_rows_html}</tbody>
        </table>
      </div>
    </div>
    </div><!-- /todayView -->
    <div id="historyView" style="display:none">
      <div class="section-header">
        <h2 id="historyTitle" data-i18n="archiveTitle">历史归档</h2>
        <div style="display:flex;align-items:center;gap:12px;">
          <span class="date" id="historyCount"></span>
          <button class="back-today-btn" onclick="switchToToday()" data-i18n="backToday">← 返回今日</button>
        </div>
      </div>
      <div id="historyContainer"></div>
    </div>
    </div><!-- /content -->

    <!-- 右栏 -->
    <aside class="sidebar sidebar-right">
      {stock_html}
      {insight_html}
    </aside>

    </div><!-- /layout -->
  </main>
  <footer>
    <p data-i18n="footer1"><strong>PC HOT</strong> — 聚焦笔记本电脑 · OEM / ODM · AI PC</p>
    <p>更新于 {now.strftime('%Y-%m-%d %H:%M')} (北京时间)</p>
    <p class="footer-sources"><span data-i18n="footerSources">数据来源：</span>{source_list_html}</p>
    <p class="footer-links">
      <a href="https://github.com/xuzhenjiangwudi-create/PC-HOT" target="_blank" rel="noopener">GitHub</a>
      · <span data-i18n="footerPowered">由 RSS + Qwen 驱动</span>
    </p>
  </footer>
  <button id="backToTop" class="back-to-top" onclick="window.scrollTo({{top:0,behavior:'smooth'}})" title="回到顶部">↑</button>
  <script>
    const I18N = {{
      zh: {{
        search: "搜索 OEM、ODM、新品发布...",
        navOverview: "本周概览",
        navHot: "精选热榜",
        navLatest: "最新精选",
        navInsight: "情报面板",
        tabRadar: "价格雷达",
        tabCompete: "竞品动态",
        tabBrands: "品牌热度",
        tabCats: "分类分布",
        hotTitle: "精选热榜（笔记本 / AI PC）",
        latestTitle: "最新精选",
        all: "全部",
        costOnly: "只看成本相关",
        reason: "推荐理由：",
        footer1: "PC HOT — 聚焦笔记本电脑 · OEM / ODM · AI PC",
        footerSources: "数据来源：",
        footerPowered: "由 RSS + Qwen 驱动",
        costBadge: "成本相关",
        heat: "热度",
        timeRange: "时间范围",
        categories: "分类筛选",
        brandRank: "本周品牌热度",
        catStats: "分类分布",
        dailyBriefing: "本周行业简报",
        aiGenerated: "AI 生成",
        todayOverview: "本周概览",
        totalNews: "总新闻数",
        costRelated: "成本/价格相关",
        sources: "数据来源",
        aiEnhanced: "AI 增强",
        priceRadar: "价格雷达",
        priceToday: "本周 {{n}} 条",
        priceRecent: "近7天 {{n}} 条",
        compCompare: "竞品动态",
        compDays: "近30天",
        today: "本周",
        lastWeek: "近7天",
        lastMonth: "近30天",
        allHistory: "全部历史",
        archiveTitle: "历史归档",
        noData: "暂无数据",
        items: "条",
        backToday: "← 返回本周",
        filterBrand: "品牌",
        allBrands: "全部品牌",
        resetFilters: "重置",
        viewCard: "卡片",
        viewTable: "表格",
        tableTitle: "情报明细表",
        showing: "显示 {{n}} / {{total}} 条",
        colTime: "时间",
        colCategory: "分类",
        colTitle: "标题与摘要",
        colBrand: "品牌",
        colSource: "来源",
        colHeat: "热度",
        cats: {{
          "AI与芯片": "AI与芯片", "OEM品牌": "OEM品牌", "ODM代工": "ODM代工",
          "成本价格": "成本价格", "市场出货": "市场出货", "产品发布": "产品发布", "综合": "综合"
        }}
      }},
      en: {{
        search: "Search OEMs, ODMs, launches...",
        navOverview: "Overview",
        navHot: "Top Stories",
        navLatest: "Latest",
        navInsight: "Insights",
        tabRadar: "Radar",
        tabCompete: "Rivals",
        tabBrands: "Brands",
        tabCats: "Categories",
        hotTitle: "Top Stories (Laptop / AI PC)",
        latestTitle: "Latest",
        all: "All",
        costOnly: "Cost only",
        reason: "Why it matters: ",
        footer1: "PC HOT — Laptop Industry · OEM / ODM · AI PC",
        footerSources: "Sources:",
        footerPowered: "Powered by RSS + Qwen",
        costBadge: "Cost",
        heat: "heat",
        timeRange: "Time Range",
        categories: "Categories",
        brandRank: "Brand Heat This Week",
        catStats: "Category Distribution",
        dailyBriefing: "Weekly Industry Briefing",
        aiGenerated: "AI Generated",
        todayOverview: "Weekly Overview",
        totalNews: "Total News",
        costRelated: "Cost/Price Related",
        sources: "Sources",
        aiEnhanced: "AI Enhanced",
        priceRadar: "Price Radar",
        priceToday: "{{n}} this week",
        priceRecent: "{{n}} in 7d",
        compCompare: "Competitors",
        compDays: "30d",
        today: "This Week",
        lastWeek: "Last Week",
        lastMonth: "Last Month",
        allHistory: "All History",
        archiveTitle: "Archive",
        noData: "No data",
      items: "items",
      backToday: "← Back to This Week",
      filterBrand: "Brand",
      allBrands: "All Brands",
      resetFilters: "Reset",
      viewCard: "Cards",
      viewTable: "Table",
      tableTitle: "Intelligence Log",
      showing: "Showing {{n}} of {{total}} entries",
      colTime: "Time",
      colCategory: "Category",
      colTitle: "Title & Summary",
      colBrand: "Brand",
      colSource: "Source",
      colHeat: "Heat",
      cats: {{
          "AI与芯片": "AI & Chips", "OEM品牌": "OEM Brands", "ODM代工": "ODM",
          "成本价格": "Cost & Price", "市场出货": "Shipments", "产品发布": "Launches", "综合": "General"
        }}
      }}
    }};

    let currentLang = localStorage.getItem("pc_hot_lang") || "zh";
    let currentTheme = localStorage.getItem("pc_hot_theme");
    if (!currentTheme) {{
      currentTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }}
    function applyTheme() {{
      document.documentElement.setAttribute("data-theme", currentTheme);
      const btn = document.getElementById("themeToggle");
      if (btn) btn.innerHTML = currentTheme === "dark"
        ? '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"></path></svg>'
        : '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"></path></svg>';
    }}
    function toggleTheme() {{
      currentTheme = currentTheme === "dark" ? "light" : "dark";
      localStorage.setItem("pc_hot_theme", currentTheme);
      applyTheme();
    }}
    applyTheme();

    function setLang(lang) {{
      currentLang = lang;
      localStorage.setItem("pc_hot_lang", lang);
      document.getElementById("btnZh").classList.toggle("active", lang === "zh");
      document.getElementById("btnEn").classList.toggle("active", lang === "en");
      applyI18n();
    }}

    function applyI18n() {{
      const t = I18N[currentLang];
      const search = document.getElementById("searchInput");
      if (search) search.placeholder = t.search;
      const tableSearch = document.getElementById("tableSearchInput");
      if (tableSearch) tableSearch.placeholder = t.search;
      document.querySelectorAll("[data-i18n]").forEach(el => {{
        const key = el.getAttribute("data-i18n");
        if (key === "priceToday" || key === "priceRecent") return;
        if (t[key]) el.textContent = t[key];
      }});
      document.querySelectorAll(".tag-btn").forEach(btn => {{
        const f = btn.dataset.filter;
        if (f === "all") btn.textContent = t.all;
        else if (f === "cost") btn.textContent = t.costOnly;
        else if (t.cats && t.cats[f]) {{
          const n = (btn.textContent.match(/\\((\\d+)\\)/) || [])[1];
          btn.textContent = n ? (t.cats[f] + " (" + n + ")") : t.cats[f];
        }}
      }});
      document.querySelectorAll("#toolbarCategory option").forEach(opt => {{
        const f = opt.value;
        if (f === "all") opt.textContent = t.all;
        else if (f === "cost") opt.textContent = t.costOnly;
        else if (t.cats && t.cats[f]) opt.textContent = t.cats[f];
      }});
      document.querySelectorAll(".cost-badge").forEach(el => {{ el.textContent = t.costBadge; }});
      document.querySelectorAll(".cat-tag").forEach(el => {{
        const raw = el.getAttribute("data-cat-key") || el.textContent.trim();
        el.setAttribute("data-cat-key", raw);
        if (t.cats && t.cats[raw]) el.textContent = t.cats[raw];
      }});
      // 分类分布卡片的分类名
      document.querySelectorAll(".cat-stat-item").forEach(el => {{
        const key = el.getAttribute("data-cat-key");
        const labelSpan = el.querySelector(".cat-stat-label span:nth-child(2)");
        if (key && labelSpan && t.cats && t.cats[key]) {{
          labelSpan.textContent = t.cats[key];
        }}
      }});
      // 价格雷达 meta（带数字占位符）
      document.querySelectorAll("[data-i18n='priceToday']").forEach(el => {{
        const m = el.textContent.match(/(\\d+)/);
        if (m) el.textContent = t.priceToday.replace("{{n}}", m[1]);
      }});
      document.querySelectorAll("[data-i18n='priceRecent']").forEach(el => {{
        const m = el.textContent.match(/(\\d+)/);
        if (m) el.textContent = t.priceRecent.replace("{{n}}", m[1]);
      }});
      document.documentElement.lang = currentLang === "zh" ? "zh-CN" : "en";
      const showZh = currentLang === "zh";
      document.querySelectorAll(".lang-zh").forEach(el => {{ el.style.display = showZh ? "" : "none"; }});
      document.querySelectorAll(".lang-en").forEach(el => {{ el.style.display = showZh ? "none" : ""; }});
      updateTableCounter();
    }}

    function fixFavicon(img) {{
      const domain = img.dataset.domain;
      if (!domain) {{ img.remove(); return; }}
      const tryNum = parseInt(img.dataset.try || '0');
      const sources = [
        'https://api.iowen.cn/favicon/' + domain + '.png',
        'https://icons.duckduckgo.com/ip3/' + domain + '.ico',
        'https://www.google.com/s2/favicons?domain=' + domain + '&sz=64'
      ];
      if (tryNum < sources.length) {{
        img.dataset.try = String(tryNum + 1);
        img.src = sources[tryNum];
      }} else {{
        img.remove();
      }}
    }}

    function scrollToFeed(id) {{
      const el = document.getElementById(id);
      if (!el) return;
      el.scrollIntoView({{ behavior: 'smooth', block: 'center' }});
      el.classList.add('highlight-flash');
      setTimeout(() => el.classList.remove('highlight-flash'), 1500);
    }}

    function switchToToday() {{
      document.querySelectorAll('.time-btn').forEach(b => b.classList.remove('active'));
      document.querySelector('.time-btn[data-range="today"]').classList.add('active');
      document.getElementById('todayView').style.display = '';
      document.getElementById('historyView').style.display = 'none';
      // 恢复今日分类计数
      document.querySelectorAll('.tag-btn').forEach(btn => {{
        const f = btn.dataset.filter;
        if (f === 'all' || f === 'cost') return;
        const orig = btn.dataset.origText;
        if (orig) btn.textContent = orig;
      }});
      syncCategoryUI('all');
      currentBrand = 'all';
      if (toolbarBrand) toolbarBrand.value = 'all';
      if (searchInput) searchInput.value = '';
      if (tableSearchInput) tableSearchInput.value = '';
      filterItems();
      window.scrollTo({{ top: 0, behavior: 'smooth' }});
    }}

    function copyLink(e, btn) {{
      e.stopPropagation();
      const link = btn.dataset.link;
      if (!link) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(link).then(() => {{
          showCopySuccess(btn);
        }}).catch(() => fallbackCopy(link, btn));
      }} else {{
        fallbackCopy(link, btn);
      }}
    }}
    function fallbackCopy(text, btn) {{
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      try {{ document.execCommand('copy'); showCopySuccess(btn); }} catch(e) {{}}
      document.body.removeChild(ta);
    }}
    function showCopySuccess(btn) {{
      const orig = btn.innerHTML;
      btn.textContent = '✓';
      btn.classList.add('copied');
      setTimeout(() => {{
        btn.innerHTML = orig;
        btn.classList.remove('copied');
      }}, 1500);
    }}

    const searchInput = document.getElementById("searchInput");
    const tableSearchInput = document.getElementById("tableSearchInput");
    const toolbarCategory = document.getElementById("toolbarCategory");
    const toolbarBrand = document.getElementById("toolbarBrand");
    const resetFiltersBtn = document.getElementById("resetFiltersBtn");
    const feedSections = document.getElementById("feedSections");
    const tableView = document.getElementById("tableView");
    const tagBtns = document.querySelectorAll(".tag-btn");
    let currentFilter = "all";
    let currentBrand = "all";
    let currentView = "card";
    // 保存初始标签文本（今日计数）
    tagBtns.forEach(btn => {{
      if (btn.dataset.filter !== 'all' && btn.dataset.filter !== 'cost') {{
        btn.dataset.origText = btn.textContent;
      }}
    }});
    function syncCategoryUI(value) {{
      currentFilter = value;
      tagBtns.forEach(b => b.classList.toggle("active", b.dataset.filter === value));
      if (toolbarCategory) toolbarCategory.value = value;
    }}
    tagBtns.forEach(btn => {{
      btn.addEventListener("click", () => {{
        syncCategoryUI(btn.dataset.filter);
        filterItems();
      }});
    }});
    if (toolbarCategory) {{
      toolbarCategory.addEventListener("change", () => {{
        syncCategoryUI(toolbarCategory.value);
        filterItems();
      }});
    }}
    if (toolbarBrand) {{
      toolbarBrand.addEventListener("change", () => {{
        currentBrand = toolbarBrand.value;
        filterItems();
      }});
    }}
    function syncSearch(val) {{
      if (searchInput) searchInput.value = val;
      if (tableSearchInput) tableSearchInput.value = val;
      filterItems();
    }}
    if (resetFiltersBtn) {{
      resetFiltersBtn.addEventListener("click", () => {{
        syncCategoryUI("all");
        currentBrand = "all";
        if (toolbarBrand) toolbarBrand.value = "all";
        if (searchInput) searchInput.value = "";
        if (tableSearchInput) tableSearchInput.value = "";
        filterItems();
      }});
    }}
    function setView(view) {{
      currentView = view;
      document.querySelectorAll(".view-btn").forEach(b => {{
        b.classList.toggle("active", b.dataset.view === view);
      }});
      if (feedSections) feedSections.style.display = view === "table" ? "none" : "";
      if (tableView) tableView.style.display = view === "table" ? "" : "none";
      updateTableCounter();
    }}
    document.querySelectorAll(".view-btn").forEach(btn => {{
      btn.addEventListener("click", () => setView(btn.dataset.view));
    }});
    // 右栏分栏切换：价格雷达 / 竞品动态 / 品牌热度 / 分类分布
    document.querySelectorAll(".insight-tab").forEach(tab => {{
      tab.addEventListener("click", () => {{
        const key = tab.dataset.insight;
        document.querySelectorAll(".insight-tab").forEach(t => {{
          t.classList.toggle("active", t === tab);
        }});
        document.querySelectorAll(".insight-pane").forEach(p => {{
          p.classList.toggle("active", p.dataset.pane === key);
        }});
      }});
    }});
    // 顶栏导航锚点
    document.querySelectorAll(".top-nav-link").forEach(link => {{
      link.addEventListener("click", (e) => {{
        e.preventDefault();
        const id = (link.getAttribute("href") || "").slice(1);
        const todayView = document.getElementById("todayView");
        if (todayView && todayView.style.display === "none") {{
          todayView.style.display = "";
          const historyView = document.getElementById("historyView");
          if (historyView) historyView.style.display = "none";
          document.querySelectorAll(".time-btn").forEach(b => b.classList.remove("active"));
          const todayBtn = document.querySelector('.time-btn[data-range="today"]');
          if (todayBtn) todayBtn.classList.add("active");
          document.querySelectorAll('.tag-btn').forEach(btn => {{
            const f = btn.dataset.filter;
            if (f === 'all' || f === 'cost') return;
            const orig = btn.dataset.origText;
            if (orig) btn.textContent = orig;
          }});
        }}
        const target = document.getElementById(id);
        if (target) target.scrollIntoView({{ behavior: "smooth", block: "start" }});
        document.querySelectorAll(".top-nav-link").forEach(l => {{
          l.classList.toggle("active", l === link);
        }});
      }});
    }});
    function updateTableCounter() {{
      const counter = document.getElementById("tableCounter");
      if (!counter) return;
      const rows = document.querySelectorAll("#intelTableBody .intel-row");
      let visible = 0;
      rows.forEach(r => {{ if (!r.classList.contains("hidden")) visible++; }});
      const t = I18N[currentLang];
      if (t.showing) {{
        counter.textContent = t.showing.replace("{{n}}", visible).replace("{{total}}", rows.length);
      }} else {{
        counter.textContent = visible + " / " + rows.length;
      }}
    }}
    function filterItems() {{
      const q = ((searchInput && searchInput.value) || "").trim().toLowerCase();
      document.querySelectorAll(".feed-item, .intel-row").forEach(item => {{
        const cat = item.dataset.cat || "";
        const title = item.dataset.title || "";
        const brand = item.dataset.brand || "";
        const isCost = item.dataset.cost === "1";
        let match = true;
        if (currentFilter === "cost") match = isCost;
        else if (currentFilter !== "all") match = cat === currentFilter;
        if (currentBrand !== "all" && brand !== currentBrand) match = false;
        if (q && !title.includes(q)) match = false;
        item.classList.toggle("hidden", !match);
      }});
      updateTableCounter();
    }}

    // ==================== 历史归档 ====================
    const HISTORY_DATA = {history_json};

    function escapeHtml(s) {{
      const d = document.createElement('div');
      d.textContent = s || '';
      return d.innerHTML;
    }}

    function renderHistoryView(days) {{
      const container = document.getElementById('historyContainer');
      const countEl = document.getElementById('historyCount');
      const now = new Date();
      let filtered = HISTORY_DATA;
      if (days > 0) {{
        const cutoff = new Date(now.getTime() - days * 86400000);
        filtered = HISTORY_DATA.filter(item => {{
          const d = new Date(item.published_at || item.first_collected_at);
          return d >= cutoff;
        }});
      }}
      filtered.sort((a, b) => new Date(b.published_at || b.first_collected_at) - new Date(a.published_at || a.first_collected_at));

      const groups = {{}};
      filtered.forEach(item => {{
        const d = new Date(item.published_at || item.first_collected_at);
        const key = d.toLocaleDateString('zh-CN');
        if (!groups[key]) groups[key] = [];
        groups[key].push(item);
      }});
      const sortedDates = Object.keys(groups).sort((a, b) => new Date(b) - new Date(a));

      const t = I18N[currentLang];
      let html = '';
      for (const date of sortedDates) {{
        html += '<div class="day-block"><div class="day-title">' + date + '</div>';
        for (const item of groups[date]) {{
          const d = new Date(item.published_at || item.first_collected_at);
          const timeStr = d.toTimeString().slice(0, 5);
          const cat = item.category || '综合';
          const catLabel = (t.cats && t.cats[cat]) || cat;
          const reasonLabel = currentLang === 'zh' ? '推荐理由：' : 'Why it matters: ';
          const brandDomains = JSON.parse('{brand_domains_json}');
          let brandPill = '';
          if (item.brand && brandDomains[item.brand]) {{
            const bd = brandDomains[item.brand];
            brandPill = '<span class="feed-meta-brand"><img src="https://favicon.im/' + bd + '?larger=true" data-domain="' + bd + '" data-try="0" alt="" loading="lazy" onerror="this.style.display=&#39;none&#39;"><span>' + escapeHtml(item.brand) + '</span></span>';
          }}
          const heat = item.heat || 0;
          let heatLevel = 5;
          if (heat >= 200) heatLevel = 1;
          else if (heat >= 150) heatLevel = 2;
          else if (heat >= 100) heatLevel = 3;
          else if (heat >= 60) heatLevel = 4;
          html += '<article class="feed-item" data-cat="' + escapeHtml(cat) + '" data-brand="' + escapeHtml(item.brand || '') + '" data-title="' + escapeHtml(((item.title || '') + ' ' + (item.title_en || '')).toLowerCase()) + '" data-cost="' + (item.cost_flag ? '1' : '0') + '">' +
            '<div class="feed-main">' +
            '<div class="feed-meta">' +
              '<span class="feed-time">' + timeStr + '</span>' +
              brandPill +
              '<span class="feed-source">' + escapeHtml(item.source || '') + '</span>' +
              '<span class="cat-tag" data-cat="' + escapeHtml(cat) + '">' + escapeHtml(catLabel) + '</span>' +
              '<span class="feed-heat heat-' + heatLevel + '">' + (heat || '0') + '°</span>' +
              '<button class="copy-btn" onclick="copyLink(event, this)" data-link="' + escapeHtml(item.link || '#') + '" title="复制链接" aria-label="复制链接"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.5.5l2-2a5 5 0 0 0-7-7l-1.5 1.5"></path><path d="M14 11a5 5 0 0 0-7.5-.5l-2 2a5 5 0 0 0 7 7l1.5-1.5"></path></svg></button>' +
            '</div>' +
            '<div class="feed-title"><a href="' + escapeHtml(item.link || '#') + '" target="_blank" rel="noopener">' +
              '<span class="lang-zh">' + escapeHtml(item.title || '') + '</span>' +
              '<span class="lang-en" style="display:none">' + escapeHtml(item.title_en || item.title || '') + '</span>' +
            '</a></div>' +
            '<div class="feed-summary">' +
              '<span class="lang-zh">' + escapeHtml(item.summary || '') + '</span>' +
              '<span class="lang-en" style="display:none">' + escapeHtml(item.summary_en || item.summary || '') + '</span>' +
            '</div>' +
            '<div class="feed-reason"><strong class="lang-zh">推荐理由：</strong><strong class="lang-en" style="display:none">Why it matters: </strong>' +
              '<span class="lang-zh">' + escapeHtml(item.reason || '') + '</span>' +
              '<span class="lang-en" style="display:none">' + escapeHtml(item.reason_en || item.reason || '') + '</span>' +
            '</div>' +
            (item.image ? '<div class="feed-image-wrap"><img class="feed-image" src="' + escapeHtml(item.image) + '" alt="" loading="lazy" onerror="this.parentElement.remove()"></div>' : '') +
            '</div>' +
          '</article>';
        }}
        html += '</div>';
      }}
      container.innerHTML = html || '<p class="no-data">' + (t.noData || '暂无数据') + '</p>';
      countEl.textContent = filtered.length + ' ' + t.items;

      // 更新分类标签的计数（基于当前历史数据）
      const catCounts = {{}};
      filtered.forEach(item => {{
        const c = item.category || '综合';
        catCounts[c] = (catCounts[c] || 0) + 1;
      }});
      document.querySelectorAll('.tag-btn').forEach(btn => {{
        const f = btn.dataset.filter;
        if (f === 'all' || f === 'cost') return;
        const count = catCounts[f] || 0;
        const label = (t.cats && t.cats[f]) || f;
        btn.textContent = label + ' (' + count + ')';
      }});
    }}

    document.querySelectorAll('.time-btn').forEach(btn => {{
      btn.addEventListener('click', () => {{
        document.querySelectorAll('.time-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        const range = btn.dataset.range;
        if (range === 'today') {{
          document.getElementById('todayView').style.display = '';
          document.getElementById('historyView').style.display = 'none';
          // 恢复今日分类计数
          document.querySelectorAll('.tag-btn').forEach(btn => {{
            const f = btn.dataset.filter;
            if (f === 'all' || f === 'cost') return;
            const orig = btn.dataset.origText;
            if (orig) btn.textContent = orig;
          }});
        }} else {{
          syncCategoryUI('all');
          document.getElementById('todayView').style.display = 'none';
          document.getElementById('historyView').style.display = '';
          renderHistoryView(parseInt(range));
          filterItems();
        }}
      }});
    }});

    setLang(currentLang);

    // 回到顶部按钮
    const backToTopBtn = document.getElementById('backToTop');
    window.addEventListener('scroll', () => {{
      if (window.scrollY > 400) {{
        backToTopBtn.classList.add('show');
      }} else {{
        backToTopBtn.classList.remove('show');
      }}
    }});
  </script>
</body>
</html>"""


def save_history(entries):
    """将本次抓取的条目追加到 data/news_history.jsonl（按 link 去重）"""
    history_path = Path("data/news_history.jsonl")
    history_path.parent.mkdir(exist_ok=True)

    existing_links = set()
    if history_path.exists():
        for line in history_path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
                if item.get("link"):
                    existing_links.add(item["link"])
            except Exception:
                continue

    now_iso = datetime.now(timezone(timedelta(hours=8))).isoformat()
    new_count = 0
    with open(history_path, "a", encoding="utf-8") as f:
        for e in entries:
            if e["link"] in existing_links:
                continue
            existing_links.add(e["link"])
            item = {
                "id": hashlib.md5(e["link"].encode()).hexdigest()[:20],
                "title": e.get("title_zh") or e["title"],
                "title_en": e.get("title_en") or e["title"],
                "summary": e.get("summary_zh") or e.get("summary") or "",
                "summary_en": e.get("summary_en") or e.get("summary") or "",
                "link": e["link"],
                "source": e["source"],
                "published_at": e["dt"].astimezone(timezone.utc).isoformat(),
                "first_collected_at": now_iso,
                "last_seen_at": now_iso,
                "category": e["category"],
                "reason": e.get("reason_zh") or e.get("reason") or default_reason(e["category"], e["cost_flag"]),
                "reason_en": e.get("reason_en") or e.get("reason") or default_reason(e["category"], e["cost_flag"]),
                "ai_enhanced": USE_OLLAMA,
                "image": e.get("image") or "",
                "brand": e.get("brand") or "",
                "cost_flag": bool(e.get("cost_flag")),
            }
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
            new_count += 1
    print(f"历史记录: 新增 {new_count} 条 → {history_path}")


def cleanup_history(max_days=90, max_items=2000):
    """清理超过 max_days 天的历史数据，保留最多 max_items 条"""
    history_path = Path("data/news_history.jsonl")
    if not history_path.exists():
        return 0

    cutoff = datetime.now(timezone.utc) - timedelta(days=max_days)
    kept = []
    removed = 0

    for line in history_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            item = json.loads(line)
            dt_str = item.get("published_at", item.get("first_collected_at", ""))
            if dt_str:
                try:
                    dt = datetime.fromisoformat(dt_str)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt >= cutoff:
                        kept.append(line)
                    else:
                        removed += 1
                        continue
                except Exception:
                    kept.append(line)
            else:
                kept.append(line)
        except Exception:
            kept.append(line)

    if len(kept) > max_items:
        kept = kept[-max_items:]

    history_path.write_text("\n".join(kept) + "\n", encoding="utf-8")
    print(f"历史清理: 删除 {removed} 条超期数据，保留 {len(kept)} 条")
    return removed


COMPETITOR_BRANDS = ["Lenovo", "Dell", "HP", "ASUS", "Acer", "Apple", "MSI"]
_COMPETITOR_LOWER = {b.lower(): b for b in COMPETITOR_BRANDS}

def get_competitor_data(history: list, days: int = 30) -> dict:
    """
    从历史数据中统计竞品动态：近 N 天各品牌新闻数、分类分布、趋势。
    返回 {brands: {name: {total, categories: {}, trend: [...]}}, total_days}
    """
    from collections import defaultdict
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    # 按天+品牌统计
    daily = defaultdict(lambda: defaultdict(int))  # {date_str: {brand: count}}
    brand_cats = defaultdict(lambda: defaultdict(int))  # {brand: {cat: count}}
    brand_total = defaultdict(int)

    for item in history:
        dt_str = item.get("published_at", item.get("first_collected_at", ""))
        if not dt_str:
            continue
        try:
            dt = datetime.fromisoformat(dt_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if dt < cutoff:
            continue
        brand = item.get("brand")
        if not brand:
            continue
        brand_std = _COMPETITOR_LOWER.get(brand.lower())
        if not brand_std:
            continue
        day_key = dt.strftime("%m-%d")
        daily[day_key][brand_std] += 1
        brand_total[brand_std] += 1
        cat = item.get("category", "综合")
        brand_cats[brand_std][cat] += 1

    # 排序：按总数从多到少
    sorted_brands = sorted(brand_total.items(), key=lambda x: -x[1])

    # 生成最近 7 天的趋势数据
    all_days = []
    for i in range(6, -1, -1):
        d = datetime.now(timezone.utc) - timedelta(days=i)
        all_days.append(d.strftime("%m-%d"))

    trend = {}
    for brand, _ in sorted_brands[:6]:
        trend[brand] = [daily.get(d, {}).get(brand, 0) for d in all_days]

    return {
        "days": days,
        "brands": [
            {
                "name": b,
                "total": brand_total[b],
                "categories": dict(brand_cats[b]),
                "trend7": trend.get(b, [0]*7),
            }
            for b, _ in sorted_brands[:6]
        ],
        "days_labels": all_days,
    }


def get_price_radar(entries: list, history: list, days: int = 7) -> dict:
    """
    价格雷达：聚合成本价格类新闻，按品牌/主题分类。
    返回 {today: [...], recent: [...], total}
    """
    today_cost = [e for e in entries if e.get("cost_flag") or e.get("category") == "成本价格"]

    # 最近 7 天历史中的成本相关
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    recent_cost = []
    for item in history:
        dt_str = item.get("published_at", item.get("first_collected_at", ""))
        if not dt_str:
            continue
        try:
            dt = datetime.fromisoformat(dt_str)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
        except Exception:
            continue
        if dt < cutoff:
            continue
        if item.get("cost_flag") or item.get("category") == "成本价格":
            recent_cost.append(item)

    # 按品牌分组统计
    by_brand = {}
    for e in today_cost + recent_cost[:30]:
        b = e.get("brand") or "其他"
        if b not in by_brand:
            by_brand[b] = 0
        by_brand[b] += 1

    sorted_brands = sorted(by_brand.items(), key=lambda x: -x[1])[:6]

    return {
        "today_count": len(today_cost),
        "recent_count": len(recent_cost),
        "days": days,
        "by_brand": sorted_brands,
    }


def data_only_mode():
    """只抓取数据并存入历史，不生成页面、不发邮件（用于每日增量采集）
    不做 AI 增强和翻译，只保留原始数据，翻译/增强留给 weekly 模式。
    """
    print("=" * 50)
    print("PC HOT · 每日数据采集（仅存历史）")
    print("=" * 50)

    entries = fetch_entries(80)  # 数据采集多抓一些，避免漏
    print(f"\n共获取 {len(entries)} 条 PC 相关资讯")
    cost_n = sum(1 for e in entries if e["cost_flag"])
    print(f"其中成本/价格相关: {cost_n} 条")

    # 用默认理由 + 不翻译（翻译留到 weekly 构建时做）
    print("\n生成基础字段...")
    for e in entries:
        e["reason"] = default_reason(e["category"], e["cost_flag"])
        # 双语字段直接等于原文（weekly 模式会重新翻译）
        if is_mostly_chinese(e["title"]):
            e["title_zh"] = e["title"]
            e["title_en"] = e["title"]
        else:
            e["title_en"] = e["title"]
            e["title_zh"] = e["title"]
        e["summary_zh"] = e.get("summary", "")
        e["summary_en"] = e.get("summary", "")
        e["reason_zh"] = e["reason"]
        e["reason_en"] = e["reason"]

    save_history(entries)
    cleanup_history()
    print(f"\n数据采集完成，已写入历史库。")
    return len(entries)


def weekly_build_mode(*, notify=False, live_quotes=True):
    """从历史取近 7 天数据，生成页面和简报，默认不发邮件。"""
    print("=" * 50)
    print("PC HOT · 每周构建（生成页面 + 简报" + (" + 邮件）" if notify else "，无邮件）"))
    print("=" * 50)

    if USE_OLLAMA:
        try:
            r = requests.get("http://localhost:11434/api/tags", timeout=5)
            models = [m["name"] for m in r.json().get("models", [])]
            print(f"检测到模型: {models}")
        except Exception as e:
            print(f"无法连接 Ollama: {e}，将使用默认推荐理由")
            globals()["USE_OLLAMA"] = False

    # 从历史数据取近 7 天（滚动窗口）的条目作为 entries
    history_all = load_history(max_items=500)
    now = datetime.now(timezone(timedelta(hours=8)))
    window_start = now.date() - timedelta(days=6)
    entries = []
    for e in history_all:
        dt_str = e.get("published_at") or e.get("first_collected_at") or e.get("dt")
        if not dt_str:
            continue
        try:
            dt = datetime.fromisoformat(dt_str)
        except Exception:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt.astimezone(timezone(timedelta(hours=8))).date() >= window_start:
            # 收紧相关性：历史库中混入的非 PC 资讯不进入页面
            if not is_history_entry_relevant(e):
                continue
            # 复制一份，避免修改 history 中原对象（导致 JSON 序列化失败）
            entry_copy = dict(e)
            entry_copy["dt"] = dt
            # 历史旧数据可能没有 cost_flag 字段，按标题/摘要重新判定
            entry_copy["cost_flag"] = bool(e.get("cost_flag")) or e.get("category") == "成本价格" or is_cost_related(
                e.get("title_zh") or e.get("title", ""),
                e.get("summary_zh") or e.get("summary", ""),
            )
            entries.append(entry_copy)
        if len(entries) >= 100:
            break

    print(f"\n近 7 天（{window_start} 至今）共 {len(entries)} 条资讯")
    if not entries:
        print("近 7 天无数据，退出")
        return 0

    cost_n = sum(1 for e in entries if e.get("cost_flag"))
    print(f"其中成本/价格相关: {cost_n} 条")

    # AI 增强推荐理由（本周前 N 条）
    n = min(MAX_ENHANCE, len(entries)) if USE_OLLAMA else min(8, len(entries))
    if USE_OLLAMA:
        print(f"\nAI 增强前 {n} 条推荐理由...")
    for i, e in enumerate(entries[:n]):
        if USE_OLLAMA:
            e["reason"] = enhance_reason(e.get("title_zh") or e["title"],
                                         e.get("summary_zh") or e.get("summary", ""),
                                         e["category"], e.get("cost_flag", False))
        print(f"  [{i+1}/{n}] {(e.get('title_zh') or e['title'])[:40]}...")

    # 确保双语字段完整（历史条目已有英文译文时直接复用，避免重复翻译）
    for e in entries:
        title_main = e.get("title_zh") or e.get("title", "")
        summary_main = e.get("summary_zh") or e.get("summary", "")
        if is_mostly_chinese(title_main):
            title_en = e.get("title_en") or ""
            summary_en = e.get("summary_en") or ""
            title_ok = bool(title_en) and not is_mostly_chinese(title_en)
            summary_ok = (not summary_main) or (bool(summary_en) and not is_mostly_chinese(summary_en))
            if title_ok and summary_ok:
                e["title_zh"] = title_main
                e["title_en"] = title_en
                e["summary_zh"] = summary_main
                e["summary_en"] = summary_en
                old_reason_zh = e.get("reason_zh") or ""
                reason_zh = e.get("reason") or old_reason_zh or default_reason(e["category"], e.get("cost_flag", False))
                e["reason_zh"] = reason_zh
                if not e.get("reason_en") or reason_zh != old_reason_zh:
                    e["reason_en"] = translate_with_qwen(reason_zh, "en") if (USE_OLLAMA and reason_zh) else reason_zh
                continue
        if not e.get("title_zh") or not e.get("title_en"):
            tz, te, sz, se, rz, re_ = bilingual_fields(
                title_main,
                summary_main,
                e.get("reason", ""),
                e.get("cost_flag", False),
                e["category"],
            )
            e["title_zh"], e["title_en"] = tz, te
            e["summary_zh"], e["summary_en"] = sz, se
            e["reason_zh"], e["reason_en"] = rz, re_

    history = load_history()

    # AI 行业简报
    print("\n生成行业简报...")
    briefing = generate_daily_briefing(entries) if USE_OLLAMA else {}
    if not briefing:
        briefing = default_briefing(entries)
        print("  使用默认简报（无 AI）")
    else:
        print("  简报生成完成")

    # 竞品动态对比数据
    competitor_data = get_competitor_data(history, days=30)
    print(f"竞品对比: {len(competitor_data['brands'])} 个品牌，近 30 天")

    # 价格雷达数据
    price_radar = get_price_radar(entries, history, days=7)
    print(f"价格雷达: 本周 {price_radar['today_count']} 条，近 7 天 {price_radar['recent_count']} 条")

    html = render_html(entries, history=history, briefing=briefing,
                       competitor_data=competitor_data, price_radar=price_radar,
                       live_quotes=live_quotes)
    Path("index.html").write_text(html, encoding="utf-8")
    print(f"\n已生成 index.html")

    save_history(entries)
    cleanup_history()

    if not notify:
        return len(entries)

    # 发送邮件通知
    try:
        from send_email import send_weekly_report
        top = [e.get("title_en") or e.get("title_zh") or e["title"] for e in entries[:6]]
        cost_n = sum(1 for e in entries if e.get("cost_flag"))
        send_weekly_report(entry_count=len(entries), cost_count=cost_n, top_titles=top)
    except Exception as e:
        print("邮件通知跳过:", e)

    return len(entries)


def main():
    parser = argparse.ArgumentParser(description="PC HOT - PC industry news aggregator")
    parser.add_argument("--data-only", action="store_true",
                        help="仅抓取数据并存入历史，不生成页面/邮件（每日增量采集用）")
    parser.add_argument("--weekly", action="store_true",
                        help="每周构建模式：从历史取本周数据，生成页面和简报")
    parser.add_argument("--send-email", action="store_true",
                        help="明确启用邮件通知，默认关闭")
    args = parser.parse_args()

    if args.data_only:
        data_only_mode()
        return

    if args.weekly:
        weekly_build_mode(notify=args.send_email)
        return

    # 默认：全流程（兼容本地测试）
    print("=" * 50)
    print("PC HOT · 聚焦 PC 行业 + 成本优先")
    print("=" * 50)

    if USE_OLLAMA:
        try:
            r = requests.get("http://localhost:11434/api/tags", timeout=5)
            models = [m["name"] for m in r.json().get("models", [])]
            print(f"检测到模型: {models}")
        except Exception as e:
            print(f"无法连接 Ollama: {e}，将使用默认推荐理由")
            globals()["USE_OLLAMA"] = False

    entries = fetch_entries(55)
    print(f"\n共获取 {len(entries)} 条 PC 相关资讯")
    cost_n = sum(1 for e in entries if e["cost_flag"])
    print(f"其中成本/价格相关: {cost_n} 条")

    # 推荐理由 + 中英双语（所有条目都生成双语字段，AI 增强仅限前 n 条）
    n = min(MAX_ENHANCE, len(entries)) if USE_OLLAMA else min(8, len(entries))
    print(f"\n处理前 {n} 条（AI 推荐理由），共 {len(entries)} 条生成双语字段...")
    for i, e in enumerate(entries):
        if i < n:
            print(f"  [{i+1}/{n}] {e['title'][:40]}...")
            if USE_OLLAMA:
                e["reason"] = enhance_reason(e["title"], e["summary"], e["category"], e["cost_flag"])
            else:
                e["reason"] = default_reason(e["category"], e["cost_flag"])
        else:
            e["reason"] = e.get("reason") or default_reason(e["category"], e["cost_flag"])
        # 所有条目都生成双语字段
        tz, te, sz, se, rz, re_ = bilingual_fields(
            e["title"], e["summary"], e["reason"], e["cost_flag"], e["category"]
        )
        e["title_zh"], e["title_en"] = tz, te
        e["summary_zh"], e["summary_en"] = sz, se
        e["reason_zh"], e["reason_en"] = rz, re_
        if i < n:
            print(f"      ZH: {tz[:36]}...")

    history = load_history()

    # AI 每日行业简报
    print("\n生成行业简报...")
    briefing = generate_daily_briefing(entries) if USE_OLLAMA else {}
    if not briefing:
        briefing = default_briefing(entries)
        print("  使用默认简报（无 AI）")
    else:
        print("  AI 简报生成完成")

    # 竞品动态对比数据
    competitor_data = get_competitor_data(history, days=30)
    print(f"竞品对比: {len(competitor_data['brands'])} 个品牌，近 30 天")

    # 价格雷达数据
    price_radar = get_price_radar(entries, history, days=7)
    print(f"价格雷达: 本周 {price_radar['today_count']} 条，近 7 天 {price_radar['recent_count']} 条")

    html = render_html(entries, history=history, briefing=briefing,
                       competitor_data=competitor_data, price_radar=price_radar)
    Path("index.html").write_text(html, encoding="utf-8")
    print(f"\n已生成 index.html")

    save_history(entries)
    cleanup_history()

    if not args.send_email:
        return

    # 发送邮件通知
    try:
        from send_email import send_weekly_report
        top = [e.get("title_en") or e.get("title_zh") or e["title"] for e in entries[:6]]
        cost_n = sum(1 for e in entries if e.get("cost_flag"))
        send_weekly_report(entry_count=len(entries), cost_count=cost_n, top_titles=top)
    except Exception as e:
        print("邮件通知跳过:", e)


if __name__ == "__main__":
    main()
