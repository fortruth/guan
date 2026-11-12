#!/usr/bin/env python3
"""子路径部署红线检查：命中任何一条即退出码 1，可直接进 CI。

扫描前端文件里的 HTML / CSS / JS / 内容源，禁止一切以 "/" 开头的硬编码根路径：
  - HTML 的 src="/...  href="/...
  - JS 里的 fetch("/... 或 '... 以及任何绝对 URL
  - CSS 里的 url(/...

另外校验：
  - index.html 用 Jinja 渲染 <base>（{{ base_href }}），保证服务端能注入挂载前缀；
  - content.json 里不出现根路径链接（内容更新时最容易漏的一处）。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = [
    ROOT / "index.html",
    ROOT / "content.json",
    *sorted((ROOT / "assets").glob("*.css")),
    *sorted((ROOT / "assets").glob("*.js")),
]

RULES: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    ".html": [
        ("HTML 根路径资源", re.compile(r'(?:src|href)\s*=\s*"/')),
    ],
    ".json": [
        ("JSON 根路径链接", re.compile(r'"(?:src|href|url)"\s*:\s*"/')),
    ],
    ".css": [
        ("CSS 根路径资源", re.compile(r"url\(\s*['\"]?/")),
    ],
    ".js": [
        ("JS 根路径请求", re.compile(r"""(?:fetch|axios\.\w+)\s*\(\s*['"`]/""")),
        ("JS 绝对 URL", re.compile(r"""['"`]https?://""")),
    ],
}

# 允许的行内例外（目前没有，保持为空以便将来加白名单时留痕）
ALLOWLIST: list[str] = []

BASE_PLACEHOLDER = "{{ base_href }}"


def main() -> int:
    failures: list[str] = []

    index = ROOT / "index.html"
    if not index.is_file():
        failures.append("缺少 index.html")
    elif BASE_PLACEHOLDER not in index.read_text(encoding="utf-8"):
        failures.append(
            f"index.html 缺少 <base> 模板占位 {BASE_PLACEHOLDER}（服务端无法注入挂载前缀）"
        )

    scanned = 0
    for path in TARGETS:
        if not path.is_file():
            continue
        scanned += 1
        rules = RULES.get(path.suffix)
        if not rules:
            continue
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if any(token in line for token in ALLOWLIST):
                continue
            for label, pattern in rules:
                if pattern.search(line):
                    rel = path.relative_to(ROOT)
                    failures.append(f"{rel}:{lineno} [{label}] {line.strip()[:120]}")

    if failures:
        print("路径检查未通过：")
        for item in failures:
            print("  x " + item)
        print("\n约定：资源与接口一律写相对路径（assets/x.css、api/profile），禁止以 / 开头。")
        return 1

    print(f"路径检查通过（扫描 {scanned} 个文件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
