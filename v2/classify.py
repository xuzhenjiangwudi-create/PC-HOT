"""Conservative bilingual rules for the V2 PC news snapshot."""
import re
import unicodedata
from urllib.parse import unquote_plus, urlsplit, urlunsplit


def pattern(expression):
    return re.compile(expression, re.I)


PC = pattern(
    r"笔记本|电脑|游戏本|轻薄本|迷你主机|工作站|台式机|一体机|主板|显卡|内存|芯片|"
    r"处理器|固态硬盘|显示器|显存|晶圆|半导体|散热器|机械键盘|鼠标|闪存|"
    r"\b(?:pcs?|laptops?|notebooks?|desktops?|workstations?|chromebooks?|macbooks?|"
    r"thinkpad\w*|zenbook\w*|ideapad\w*|omnibook\w*|vivobook\w*|probook\w*|"
    r"windows(?: 1[01])?|macos|motherboards?|monitors?|keyboards?|graphics cards?|"
    r"cpu[s]?|gpu[s]?|npu[s]?|ryzen|geforce|radeon|rtx|dram|ram|nand|hbm\w*|"
    r"ssds?|nvme|(?:lp)?ddr[345]\w*|core ultra|processors?|semiconductors?|tsmc)\b|"
    r"英特尔|英伟达|台积电|美光|海力士|晶圆代工|联电|游戏掌机|拯救者|"
    r"\b(?:intel|amd|nvidia|micron|sk hynix|legion|rog ally|xps|mac mini|proart|"
    r"surface pro|predator helios|thinkbook|zenbook|elitebook|steam deck)\b"
)
OFF_TOPIC = pattern(
    r"洗碗机|洗衣机|冰箱|扫地机|智能手表|投影仪|汽车|电动车|手机|平板|相机|耳机|"
    r"\b(?:smartphones?|iphone\w*|ipads?|android|smartwatches?|cameras?|earbuds?|"
    r"projectors?|headphones?|smart tvs?|dlc|playstation|xbox|nintendo)\b"
)
COMPONENT = pattern(
    r"内存|显卡|处理器|芯片|面板|电池|闪存|晶圆|存储|显存|固态硬盘|半导体|制程|"
    r"\b(?:memory|dram|ram|nand|flash|hbm\w*|(?:lp)?ddr[345]\w*|ssds?|gpus?|"
    r"cpus?|processors?|graphics cards?|chips?|panels?|batteries|battery|wafers?|rtx)\b"
)
PRICE = pattern(
    r"涨价|降价|调价|提价|报价|合约价|现货价|价格|成本|缺货|短缺|供不应求|供应紧张|"
    r"\b(?:pric(?:es?|ing)|costs?|shortages?|scarcity|supply crunch|pricey|more expensive)\b"
)
RETAIL = pattern(
    r"促销|特价|折扣|优惠|直降|到手|国补|仅售|立减|黑五|黑色星期五|双十一|降价(?:至|到|\s*\d)|历史(?:新低|最低)|"
    r"\b(?:deals?|discount\w*|coupon\w*|black friday|cyber monday|on sale|lowest price|"
    r"save|bargain|drops? to|off at|all.time low)\b|\$\s?[\d,.]+\s+off\b|\d+%\s*off"
)
LAUNCH = pattern(r"发布|推出|上市|开售|亮相|首发|预告|\b(?:launch\w*|debuts?|announc\w*|unveil\w*|introduc\w*)\b")
REVIEW = pattern(r"评测|测评|实测|体验|选购|\b(?:reviews?|benchmarks?|how to|best|tested)\b")
MARKET = pattern(r"出货量|市场份额|市占率|\b(?:shipments|market share|pc sales)\b")
CHIP = pattern(r"芯片|处理器|显卡|核显|独显|\b(?:ai pc|npu|chipsets?|cpus?|gpus?|ryzen|rtx|radeon|core ultra|snapdragon x\w*)\b")
ODM = pattern(r"代工厂|广达电脑|仁宝电脑|纬创|英业达|\b(?:odms?|quanta computer|compal|wistron|inventec)\b")
OEM = pattern(r"联想|华硕|惠普|戴尔|宏碁|\b(?:lenovo|asus|hp|dell|acer|msi|apple|oem)\b")
FINANCE = pattern(r"财报|财年|业绩|营收|利润|裁员|\b(?:earnings|revenue|profit|layoffs)\b")
SYSTEM = pattern(r"笔记本|游戏本|迷你主机|整机|掌机|\b(?:laptops?|notebooks?|gaming pc|desktop pc|macbook|expertbook|legion go|surface pro|handheld|pcs? costs?)\b")
SUPPLY = pattern(r"短缺|缺货|合约价|批发价|内存价格|内存成本|\b(?:shortage|wholesale|supply|memory prices?)\b")
UNRELATED_COST = pattern(r"送修|换修|算力成本|维修|求婚|婚礼|\b(?:wedding|podcast|repair|gpu shield)\b")
MOBILE = pattern(r"手机|洗碗机|智能手表|平板开售|\b(?:redmi note|iphone \d+|smartphones?|smartwatches?)\b")
PC_CONTEXT = pattern(r"电脑|笔记本|台式机|显卡|\b(?:pcs?|laptops?|desktop|windows|macbook)\b")


def canonical_url(link):
    parts = urlsplit(link.strip())
    if parts.scheme not in ('http', 'https') or not parts.hostname:
        raise ValueError('invalid article link')
    query = []
    for part in parts.query.split('&'):
        key = unquote_plus(part.partition('=')[0]).lower()
        if not key.startswith('utm_') and key not in ('fbclid', 'gclid', 'msclkid'):
            query.append(part)
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, '&'.join(query), ''))


def classify(item):
    title = unicodedata.normalize('NFKC', item['title'] + ' ' + (item.get('title_en') or ''))
    if MOBILE.search(title) and not PC_CONTEXT.search(title):
        return None
    if not PC.search(title) and not (OEM.search(title) and FINANCE.search(title)):
        if OFF_TOPIC.search(title):
            return None
        summary = (item.get('summary') or '') + ' ' + (item.get('summary_en') or '')
        if not PC.search(summary) and not ODM.search(title):
            return None
    if RETAIL.search(title):
        return '零售促销'
    if (COMPONENT.search(title) and PRICE.search(title)
            and not UNRELATED_COST.search(title)
            and (not SYSTEM.search(title) or SUPPLY.search(title))):
        return '成本价格'
    for rule, category in (
        (MARKET, '市场出货'), (ODM, 'ODM代工'), (REVIEW, '评测选购'),
        (LAUNCH, '产品发布'), (CHIP, 'AI与芯片'), (OEM, 'OEM品牌'),
    ):
        if rule.search(title):
            return category
    return '综合'
