#!/usr/bin/env bash
# 子路径契约冒烟测试：验证页面、静态资源、接口在 / 与 /site/ 两种挂载下都通，
# 且页面四段文案确实来自 content.json（页面与 /api/profile 同源）。
# 用法：BASE_URL=http://127.0.0.1:8080 bash scripts/smoke.sh
set -uo pipefail

BASE_URL="${BASE_URL:-http://127.0.0.1:8080}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

PASS=0
FAIL=0

ok()   { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }

# fetch <outfile> <url> [curl args...] -> 打印 HTTP 状态码
fetch() {
  local out="$1"; shift
  local url="$1"; shift
  curl -sS -o "$out" -w '%{http_code}' --max-time 10 "$@" "$url" 2>/dev/null || echo "000"
}

expect_status() {
  local desc="$1" expect="$2" got="$3"
  if [ "$got" = "$expect" ]; then ok "$desc（$got）"; else bad "$desc：期望 $expect，实际 $got"; fi
}

expect_contains() {
  local desc="$1" needle="$2" file="$3"
  if grep -qF -- "$needle" "$file"; then ok "$desc"; else bad "$desc（未找到：$needle）"; fi
}

expect_absent() {
  local desc="$1" needle="$2" file="$3"
  if grep -qF -- "$needle" "$file"; then bad "$desc（出现了：$needle）"; else ok "$desc"; fi
}

# expect_json_eq <desc> <dotted.path> <expected> <file>
# 按 JSON 结构取值比较，不依赖序列化格式（紧凑 / 缩进都能过）
expect_json_eq() {
  local desc="$1" path="$2" expected="$3" file="$4" got
  got=$(python3 - "$path" "$file" <<'PY'
import json, sys
path, file = sys.argv[1], sys.argv[2]
try:
    cur = json.load(open(file, encoding="utf-8"))
except Exception as exc:  # JSON 不合法也是明确失败
    print(f"<invalid json: {exc}>")
    sys.exit(0)
for part in path.split("."):
    if not isinstance(cur, dict) or part not in cur:
        print("<missing>")
        sys.exit(0)
    cur = cur[part]
print(json.dumps(cur, ensure_ascii=False))
PY
)
  if [ "$got" = "$expected" ]; then ok "$desc（$got）"; else bad "$desc：期望 $expected，实际 $got"; fi
}

echo "冒烟测试目标：$BASE_URL"

echo "[1] 根路径直连"
PAGE="$TMP_DIR/root.html"
code=$(fetch "$PAGE" "$BASE_URL/")
expect_status "GET / 返回 200" "200" "$code"
expect_contains "根路径注入 <base href=\"./\">" '<base href="./">' "$PAGE"
expect_contains "四段标题齐全（我是谁）" "我是谁" "$PAGE"
expect_contains "四段标题齐全（专业方向）" "专业方向" "$PAGE"
expect_contains "四段标题齐全（代表成果）" "代表成果" "$PAGE"
expect_contains "四段标题齐全（联系我）" "联系我" "$PAGE"
expect_contains "模板已渲染（无残留 {{ ）" "data-copy=\"who\"" "$PAGE"
expect_absent "无未渲染的 Jinja 标记" "{{ section" "$PAGE"
expect_contains "联系方式已渲染" "contact@sandy-profile.com" "$PAGE"

echo "[1b] 首屏两行（主标题 + 副标题）"
expect_contains "首屏主标题＝资深投资人 · 连续创业者" "<h1 class=\"hero-title\"" "$PAGE"
expect_contains "首屏主标题文案" "资深投资人 · 连续创业者" "$PAGE"
expect_contains "首屏副标题文案" "Sandy Peng 的个人履历" "$PAGE"
expect_contains "浏览器标签页标题" "Sandy Peng ｜ 资深投资人 · 金融科技企业家" "$PAGE"
expect_contains "页头姓名" "Sandy" "$PAGE"

echo "[2] 子路径挂载（X-Forwarded-Prefix: /site）"
SITE="$TMP_DIR/site.html"
code=$(fetch "$SITE" "$BASE_URL/site/" -H 'X-Forwarded-Prefix: /site')
expect_status "GET /site/ 返回 200" "200" "$code"
expect_contains "注入 <base href=\"/site/\">" '<base href="/site/">' "$SITE"

echo "[3] 静态资源"
CSS="$TMP_DIR/styles.css"
code=$(fetch "$CSS" "$BASE_URL/assets/styles.css")
expect_status "GET /assets/styles.css 返回 200" "200" "$code"
expect_contains "CSS 内容正确" "--font-sans" "$CSS"
code=$(fetch "$TMP_DIR/site.css" "$BASE_URL/site/assets/styles.css" -H 'X-Forwarded-Prefix: /site')
expect_status "GET /site/assets/styles.css 返回 200" "200" "$code"
code=$(fetch "$TMP_DIR/main.js" "$BASE_URL/assets/main.js")
expect_status "GET /assets/main.js 返回 200" "200" "$code"

echo "[4] 接口"
API="$TMP_DIR/api.json"
code=$(fetch "$API" "$BASE_URL/api/profile")
expect_status "GET /api/profile 返回 200" "200" "$code"
expect_contains "接口返回四段文案" '"sections"' "$API"
expect_json_eq "接口标明四段数量" "sectionCount" "4" "$API"
code=$(fetch "$TMP_DIR/site-api.json" "$BASE_URL/site/api/profile" -H 'X-Forwarded-Prefix: /site')
expect_status "GET /site/api/profile 返回 200" "200" "$code"
HEALTH="$TMP_DIR/health.json"
code=$(fetch "$HEALTH" "$BASE_URL/healthz")
expect_status "GET /healthz 返回 200" "200" "$code"
expect_json_eq "健康检查通过" "status" '"ok"' "$HEALTH"
echo "   info /healthz: $(cat "$HEALTH")"

echo "[5] 反向断言：不得出现硬编码根路径"
expect_absent '无 href="/assets'  'href="/assets'  "$PAGE"
expect_absent '无 src="/assets'   'src="/assets'   "$PAGE"
expect_absent '无 fetch("/api'    'fetch("/api'    "$PAGE"
expect_absent '无 fetch("/api（子路径页）' 'fetch("/api' "$SITE"

echo "[6] 非法前缀不能注入到 <base>"
EVIL="$TMP_DIR/evil.html"
code=$(fetch "$EVIL" "$BASE_URL/" -H 'X-Forwarded-Prefix: /../evil')
expect_status "非法前缀仍返回 200" "200" "$code"
expect_contains "非法前缀回退为 <base href=\"./\">" '<base href="./">' "$EVIL"

echo "[7] 页面四段与 /api/profile 同源，且各段 60~100 字"
if python3 - "$PAGE" "$API" <<'PY'
import json
import re
import sys
from pathlib import Path

page = Path(sys.argv[1]).read_text(encoding="utf-8")
api = json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))

pairs = re.findall(r'data-copy="([a-z]+)"[^>]*>(.*?)</p>', page, re.S)
strip = lambda s: re.sub(r"\s+", "", re.sub(r"<[^>]+>", "", s))
page_map = {key: strip(body) for key, body in pairs}

problems = []
if len(pairs) != 4:
    problems.append(f"页面解析到 {len(pairs)} 段，期望 4 段")

for section in api.get("sections", []):
    key = section.get("key")
    text = strip(section.get("text", ""))
    if page_map.get(key) != text:
        problems.append(f"{key}: 页面与接口文案不一致")
    if not 60 <= len(text) <= 100:
        problems.append(f"{key}: {len(text)} 字，超出 60~100")

for problem in problems:
    print("  x " + problem)
sys.exit(1 if problems else 0)
PY
then ok "四段文案与接口一致且长度合规"; else bad "四段文案与接口不一致或长度越界"; fi

echo "[8] 履历事实核对（机构名 / 年份 / 金额按履历原文，不许改写）"
FACTS=(
  # 01 我是谁
  "清华大学经济管理学院" "2008" "哈佛商学院" "MBA" "贝克学者" "CFA"
  "中金" "高盛" "高瓴资本" "分析师" "副总裁" "投资总监" "2018" "晟睿科技"
  "创始人" "董事长" "CEO"
  # 02 专业方向
  "长期主义" "深度研究" "金融科技" "企业服务" "消费升级"
  "企业估值" "并购重组" "资本市场运作" "跨周期资产配置" "达沃斯" "博鳌"
  # 03 代表成果
  "30 亿美元" "跨境并购" "2,000 万" "5 亿美元" "800 亿元"
  "2025" "香港联交所" "2026" "Tmax" "智能体城邦" "1,500 人"
  # 04 联系我
  "contact@sandy-profile.com" "清华大学经管学院" "客座讲师" "亚洲金融科技协会" "女性创业者"
)
fact_missing=0
for needle in "${FACTS[@]}"; do
  if ! grep -qF -- "$needle" "$PAGE"; then
    bad "页面缺少履历事实：$needle"
    fact_missing=$((fact_missing + 1))
  fi
done
if [ "$fact_missing" -eq 0 ]; then ok "履历事实 ${#FACTS[@]} 项在页面上齐全"; fi

echo "[9] 旧占位内容零残留（上一版人物 / 邮箱）"
for literal in "李明轩" "hello@example.com" "数字产品设计" "占位内容" "排版示例"; do
  expect_absent "无旧内容「$literal」" "$literal" "$PAGE"
done

echo
echo "通过 $PASS 项，失败 $FAIL 项"
[ "$FAIL" -eq 0 ] || exit 1
