#!/usr/bin/env python3
"""文案内容检查（content.json 为唯一内容源）。

校验项：
  1. 四段文案齐全且顺序固定：who / focus / work / contact；
  2. 标题与约定一致：我是谁 / 专业方向 / 代表成果 / 联系我；
  3. 每段文案 60~100 字（按非空白字符计，与 app.py 的校验口径一致）；
  4. 联系方式是合法邮箱、必填字段非空；
  5. 首屏两行（pageTitle / lede.title / lede.subtitle）齐全；
  6. 履历事实核对：机构名、年份、金额必须与用户提供的履历一致（见 FACT_CHECKS）；
  7. 旧占位文案不得残留（见 STALE_LITERALS），避免页面上出现自相矛盾的内容；
  8. docs/page-spec.md 里的四段引文必须与 content.json 逐段逐字一致（防文档漂移）；
  9. 四段文案里的年份必须落在 DOCUMENTED_YEARS 内（素材里没有的年份 = 编造履历）；
 10. 全名「Sandy Peng」必须出现在约定的三处：标签页标题（pageTitle）、副标题（lede.subtitle）、
     我是谁首句（sections[who].text）——素材 3 明确规定了全名出现的位置，少一处即失败。

内容不合规时退出码 1，可直接进 CI / pre-commit。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content.json"

SECTION_KEYS = ("who", "focus", "work", "contact")
SECTION_TITLES = {
    "who": "我是谁",
    "focus": "专业方向",
    "work": "代表成果",
    "contact": "联系我",
}
MIN_LEN, MAX_LEN = 60, 100
TAG_RE = re.compile(r"<[^>]+>")

# 全名（素材 3：副标题、我是谁首句、标签页标题都用全名）
FULL_NAME = "Sandy Peng"

# 履历事实核对：机构名、年份、金额按用户提供的履历原文保留，不许改写、不许编造。
# 履历更新时同步改这张表——它既是自检清单，也是「不许编造」的执行点。
FACT_CHECKS: dict[str, tuple[str, ...]] = {
    # 01 我是谁：全名首句 + 学历（含荣誉）+ 职业路径（含职级）+ 创业与当前身份
    "who": (
        FULL_NAME,
        "清华大学经济管理学院",
        "2008",
        "哈佛商学院",
        "MBA",
        "贝克学者",
        "CFA",
        "中金",
        "高盛",
        "高瓴资本",
        "分析师",
        "副总裁",
        "投资总监",
        "2018",
        "晟睿科技",
        "创始人",
        "董事长",
        "CEO",
    ),
    # 02 专业方向：投资哲学 + 三大赛道 + 四项专业能力 + 国际会议
    "focus": (
        "长期主义",
        "深度研究",
        "金融科技",
        "企业服务",
        "消费升级",
        "企业估值",
        "并购重组",
        "资本市场运作",
        "跨周期资产配置",
        "达沃斯",
        "博鳌",
    ),
    # 03 代表成果：投资期交易额 + 晟睿科技（用户/融资/AUM/上市/团队）+ Tmax 智能体城邦
    # 素材 3：2026 年创办 Tmax 智能体城邦「并进代表成果，和晟睿并列写」，故两者必须同时出现在本段
    "work": (
        "30 亿美元",
        "跨境并购",
        "晟睿科技",
        "2,000 万",
        "5 亿美元",
        "800 亿元",
        "2025",
        "香港联交所",
        "1,500 人",
        "2026",
        "Tmax",
        "智能体城邦",
    ),
    # 04 联系我：邮箱 + 社会任职（客座讲师/协会）+ 公益
    "contact": (
        "contact@sandy-profile.com",
        "清华大学经管学院",
        "客座讲师",
        "亚洲金融科技协会",
        "女性创业者",
    ),
}

# 旧占位内容（上一版示例人物）一旦残留，就说明页面在说假话，直接判失败
STALE_LITERALS = ("李明轩", "hello@example.com", "数字产品设计", "占位内容", "排版示例")

# 履历素材里出现过的年份（2004 入学 / 2008 本科毕业 / 2010–2012 HBS / 2015 CFA /
# 2018 创业 / 2021、2022 财富 40U40 / 2023 独角兽榜+福布斯 / 2024 YGL / 2025 港股上市 /
# 2026 创办 Tmax 智能体城邦——素材 3 明确给出的新事实）。
# 四段文案里只要出现素材没有的年份（比如被人顺手写成「2027 年又拿了什么奖」），即判失败——
# 这是「不许编造」的第二道闸门：机构名靠 FACT_CHECKS 正向核对，年份靠白名单反向拦截。
DOCUMENTED_YEARS = frozenset(
    {2004, 2008, 2010, 2012, 2015, 2018, 2021, 2022, 2023, 2024, 2025, 2026}
)
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")


def plain_length(text: str) -> int:
    return len(re.sub(r"\s+", "", TAG_RE.sub("", text)))


def main() -> int:
    if not CONTENT.is_file():
        print("缺少 content.json")
        return 1

    try:
        data = json.loads(CONTENT.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"content.json 不是合法 JSON：第 {exc.lineno} 行 {exc.msg}")
        return 1

    failures: list[str] = []

    for field in ("name", "role", "pageTitle", "description", "updated"):
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            failures.append(f"content.json 缺少非空字段 {field}")

    lede = data.get("lede") if isinstance(data.get("lede"), dict) else {}
    for field in ("title", "subtitle"):
        value = lede.get(field)
        if not isinstance(value, str) or not value.strip():
            failures.append(f"content.json 缺少首屏文案 lede.{field}（首屏两行）")

    # 全名三处：标签页标题、副标题、我是谁首句（素材 3 指定的位置，少一处即失败）
    page_title = data.get("pageTitle")
    if isinstance(page_title, str) and page_title.strip() and FULL_NAME not in page_title:
        failures.append(f"pageTitle 未使用全名「{FULL_NAME}」：{page_title}（素材要求标签页标题用全名）")
    lede_subtitle = lede.get("subtitle")
    if (
        isinstance(lede_subtitle, str)
        and lede_subtitle.strip()
        and FULL_NAME not in lede_subtitle
    ):
        failures.append(f"lede.subtitle 未使用全名「{FULL_NAME}」：{lede_subtitle}（素材要求副标题用全名）")

    contact = data.get("contact") if isinstance(data.get("contact"), dict) else {}
    email = str(contact.get("email") or "").strip()
    if not email:
        failures.append("content.json 缺少 contact.email")
    elif "@" not in email or " " in email:
        failures.append(f"contact.email 不是合法邮箱：{email}")

    sections = data.get("sections")
    if not isinstance(sections, list):
        failures.append("content.json 的 sections 必须是数组")
        sections = []

    keys = [s.get("key") if isinstance(s, dict) else None for s in sections]
    if len(sections) != len(SECTION_KEYS):
        failures.append(f"期望 4 段文案，实际 {len(sections)} 段")
    elif tuple(keys) != SECTION_KEYS:
        failures.append(
            "sections 的 key 顺序必须是 " + " / ".join(SECTION_KEYS) + f"，实际 {keys}"
        )

    for section in sections:
        if not isinstance(section, dict):
            failures.append("sections 中存在非对象元素")
            continue
        key = str(section.get("key") or "?")
        title = section.get("title")
        text = section.get("text")
        if not isinstance(text, str) or not text.strip():
            failures.append(f"{key}: 缺少文案 text")
            continue
        if title != SECTION_TITLES.get(key):
            failures.append(f"{key}: 标题应为 {SECTION_TITLES.get(key)}，实际 {title}")
        length = plain_length(text)
        status = "OK  " if MIN_LEN <= length <= MAX_LEN else "FAIL"
        print(f"  {status} {key:<8} {length:>3} 字")
        if not MIN_LEN <= length <= MAX_LEN:
            failures.append(f"{key}: {length} 字（要求 {MIN_LEN}~{MAX_LEN}）")

        # 履历事实核对：机构名/年份/金额必须与用户提供的履历一致，不许改写、不许编造
        needles = FACT_CHECKS.get(key, ())
        missing = [needle for needle in needles if needle not in text]
        if missing:
            failures.append(f"{key}: 文案缺少履历事实 {'、'.join(missing)}（请照履历原文补回）")
        else:
            print(f"  OK   {key:<8} 履历事实 {len(needles)} 项核对通过")

        # 年份白名单：文案里出现素材没有的年份 = 编造履历，直接失败
        unknown_years = sorted(
            {int(y) for y in YEAR_RE.findall(text)} - DOCUMENTED_YEARS
        )
        if unknown_years:
            failures.append(
                f"{key}: 文案出现履历素材里没有的年份 "
                + "、".join(f"{y} 年" for y in unknown_years)
                + "（勿编造；如确有其事，请先在 docs/page-spec.md 记录素材出处并更新 DOCUMENTED_YEARS）"
            )

    # 全名三处的第三处：我是谁首句必须是「我是 Sandy Peng」，不是「我是 Sandy」
    who_text = next(
        (s.get("text") for s in sections if isinstance(s, dict) and s.get("key") == "who"),
        None,
    )
    if isinstance(who_text, str) and not who_text.lstrip().startswith(f"我是 {FULL_NAME}"):
        failures.append(
            f"who 段首句应为「我是 {FULL_NAME}…」，实际开头「{who_text[:12]}…」（素材要求首句用全名）"
        )

    # 文档漂移检查：docs/page-spec.md 抄录的四段文案必须与 content.json 一字不差
    spec = ROOT / "docs" / "page-spec.md"
    if spec.is_file():
        spec_text = spec.read_text(encoding="utf-8")
        drift = [
            section["key"]
            for section in sections
            if isinstance(section, dict)
            and isinstance(section.get("text"), str)
            and section["text"] not in spec_text
        ]
        if drift:
            failures.append(
                "docs/page-spec.md 的四段引文与 content.json 不一致："
                + "、".join(drift)
                + "（改文案时把 spec 里的引文一起换掉）"
            )
        else:
            print(f"  OK   文档一致 docs/page-spec.md 抄录 {len(sections)} 段文案与 content.json 相同")

    # 模板必须由 content.json 渲染四段（硬编码文案会与 /api/profile 脱钩）
    index = ROOT / "index.html"
    if not index.is_file():
        failures.append("缺少 index.html")
    else:
        html = index.read_text(encoding="utf-8")
        required = (
            'data-copy="{{ section.key }}"',
            "{{ section.text }}",
            "{{ section.title }}",
        )
        for snippet in required:
            if snippet not in html:
                failures.append(f"index.html 缺少模板占位：{snippet}（四段应与 content.json 同源）")
        if 'id="{{ section.key }}"' not in html:
            failures.append('index.html 缺少章节锚点占位 id="{{ section.key }}"')

    # 旧占位内容残留扫描：页面、样式、脚本里再出现上一版人物/邮箱，页面就在说假话
    page_targets = (
        CONTENT,
        ROOT / "index.html",
        ROOT / "assets" / "main.js",
        ROOT / "assets" / "styles.css",
    )
    # 说明性文档只扫「人物身份」这类硬事实，避免把讲解性文字误判为残留
    doc_targets = (
        ROOT / "README.md",
        ROOT / "docs" / "page-spec.md",
        ROOT / "exoself.publication.json",
    )
    doc_literals = tuple(lit for lit in STALE_LITERALS if "@" in lit or len(lit) == 3)

    stale_hits: list[str] = []
    scanned = 0
    for target in page_targets + doc_targets:
        if not target.is_file():
            continue
        scanned += 1
        body = target.read_text(encoding="utf-8")
        literals = STALE_LITERALS if target in page_targets else doc_literals
        for literal in literals:
            if literal in body:
                stale_hits.append(f"{target.relative_to(ROOT)} 仍含旧占位内容「{literal}」")
    if stale_hits:
        failures.extend(stale_hits)
    else:
        print(f"  OK   旧占位内容零残留（扫描 {scanned} 个文件）")

    if failures:
        print("文案检查未通过：")
        for item in failures:
            print("  x " + item)
        return 1

    print(f"文案检查通过（{len(sections)} 段，各 {MIN_LEN}~{MAX_LEN} 字；邮箱 {email}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
