#!/usr/bin/env python3
"""个人专业展示页 · 单容器后端（Flask）

职责很窄，只有四件事：
1. 读取 content.json（页面四段文案的唯一内容源），做结构与字数校验；
2. 用它服务端渲染 index.html，并把 <base href> 注入成当前挂载前缀（子路径部署必需）；
3. 托管 assets/ 下的 CSS 与 JS；
4. 提供 /api/profile 与 /healthz。

约定：
- 只监听一个端口（默认 8080），静态页面与接口同源，前端不需要写域名；
- 页面里所有资源/接口引用都是相对路径，配合 <base> 在 /site/ 这类子路径下可用；
- CSP 带 base-uri 'self'（写成 'none' 会让 <base> 静默失效）；
- content.json 每次请求现读（带 mtime 缓存），改文案不用重启进程；
- 内容不合法时显式报错：页面 500 并说明原因，/healthz 返回 503，不静默出半成品页面。
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from flask import Flask, Response, jsonify, render_template, request, send_from_directory

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_DIR = os.path.join(APP_DIR, "assets")
CONTENT_FILE = os.path.join(APP_DIR, "content.json")
PORT = int(os.environ.get("PORT", "8080"))
# 进程启动标记：/healthz 会带出来，用于识别「改了 app.py 却没重启」这类错误
STARTED_AT = datetime.now(timezone.utc).isoformat(timespec="seconds")

PREFIX_HEADER = "X-Forwarded-Prefix"
SAFE_PREFIX_RE = re.compile(r"^/[A-Za-z0-9._~!$&'()*+,;=:@%/-]*$")

# 页面四段的固定顺序；API、模板与校验脚本共用这一个约定
SECTION_KEYS = ("who", "focus", "work", "contact")
SECTION_TITLES = {
    "who": "我是谁",
    "focus": "专业方向",
    "work": "代表成果",
    "contact": "联系我",
}
MIN_LEN, MAX_LEN = 60, 100
TAG_RE = re.compile(r"<[^>]+>")

app = Flask(__name__, static_folder=None, template_folder=APP_DIR)
app.json.ensure_ascii = False
app.config["JSON_SORT_KEYS"] = False
# 预览/演示场景：改模板立即生效，不用重启进程
app.config["TEMPLATES_AUTO_RELOAD"] = True


class ContentError(Exception):
    """content.json 缺失/格式错误/字数越界。调用方必须显式暴露，不吞掉。"""


# --------------------------------------------------------------------------
# 内容源（content.json）读取与校验
# --------------------------------------------------------------------------
_content_cache: dict[str, object] = {"mtime": None, "data": None}


def plain_length(text: str) -> int:
    """按非空白字符计数（与 scripts/check_copy.py 的口径一致）。"""
    return len(re.sub(r"\s+", "", TAG_RE.sub("", text)))


def _require_str(mapping: dict, field: str, where: str) -> str:
    value = mapping.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ContentError(f"{where} 缺少非空字符串字段 {field}")
    return value.strip()


def validate_content(raw: object) -> dict:
    """校验并规整 content.json。任何不合规都抛 ContentError，附带可定位的说明。"""
    if not isinstance(raw, dict):
        raise ContentError("content.json 顶层必须是对象")

    name = _require_str(raw, "name", "content.json")
    role = _require_str(raw, "role", "content.json")
    page_title = _require_str(raw, "pageTitle", "content.json")
    description = _require_str(raw, "description", "content.json")
    updated = _require_str(raw, "updated", "content.json")
    initial = str(raw.get("initial") or name[:1]).strip() or name[:1]

    # 首屏两行：主标题（定位）+ 副标题（谁的履历）。缺任一行都算内容不合规，
    # 因为方案明确要求首屏就是这两行，不允许模板里偷偷兜底成别的文案。
    lede = raw.get("lede")
    if not isinstance(lede, dict):
        raise ContentError("content.json 缺少对象字段 lede（首屏主标题/副标题）")
    lede_title = _require_str(lede, "title", "lede")
    lede_subtitle = _require_str(lede, "subtitle", "lede")

    contact = raw.get("contact")
    if not isinstance(contact, dict):
        raise ContentError("content.json 缺少对象字段 contact")
    email = _require_str(contact, "email", "contact")
    if "@" not in email or " " in email:
        raise ContentError(f"contact.email 不是合法邮箱：{email}")

    sections = raw.get("sections")
    if not isinstance(sections, list):
        raise ContentError("content.json 的 sections 必须是数组")
    if len(sections) != len(SECTION_KEYS):
        raise ContentError(
            f"sections 必须正好 {len(SECTION_KEYS)} 段"
            f"（{' / '.join(SECTION_TITLES[k] for k in SECTION_KEYS)}），实际 {len(sections)} 段"
        )

    normalized: list[dict] = []
    for index, section in enumerate(sections):
        where = f"sections[{index}]"
        if not isinstance(section, dict):
            raise ContentError(f"{where} 必须是对象")
        key = _require_str(section, "key", where)
        if key != SECTION_KEYS[index]:
            raise ContentError(
                f"{where}.key 应为 {SECTION_KEYS[index]}（顺序固定），实际 {key}"
            )
        no = _require_str(section, "no", where)
        title = _require_str(section, "title", where)
        text = _require_str(section, "text", where)
        if title != SECTION_TITLES[key]:
            raise ContentError(
                f"{where}.title 应为 {SECTION_TITLES[key]}，实际 {title}"
            )
        length = plain_length(text)
        if not MIN_LEN <= length <= MAX_LEN:
            raise ContentError(
                f"{where}（{key}）文案 {length} 字，超出 {MIN_LEN}~{MAX_LEN} 字要求"
            )
        normalized.append(
            {"key": key, "no": no, "title": title, "text": text, "length": length}
        )

    return {
        "name": name,
        "role": role,
        "page_title": page_title,
        "initial": initial,
        "description": description,
        "updated": updated,
        "lede": {"title": lede_title, "subtitle": lede_subtitle},
        "contact": {
            "email": email,
            "actionLabel": str(contact.get("actionLabel") or "写信给我"),
            "copyLabel": str(contact.get("copyLabel") or "复制邮箱"),
            "note": str(contact.get("note") or ""),
        },
        "sections": normalized,
    }


def load_content() -> dict:
    """按 mtime 缓存读取 content.json；文件不可读/不合法时抛 ContentError。"""
    try:
        mtime = os.path.getmtime(CONTENT_FILE)
    except OSError as exc:
        raise ContentError(f"读取不到内容文件 content.json（{exc.__class__.__name__}）") from exc

    if _content_cache["mtime"] == mtime and _content_cache["data"] is not None:
        return _content_cache["data"]  # type: ignore[return-value]

    try:
        with open(CONTENT_FILE, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except json.JSONDecodeError as exc:
        raise ContentError(f"content.json 不是合法 JSON：第 {exc.lineno} 行 {exc.msg}") from exc
    except OSError as exc:
        raise ContentError(f"读取不到内容文件 content.json（{exc.__class__.__name__}）") from exc

    data = validate_content(raw)
    _content_cache["mtime"] = mtime
    _content_cache["data"] = data
    return data


# --------------------------------------------------------------------------
# 子路径前缀处理
# --------------------------------------------------------------------------
def normalize_prefix(raw: str | None) -> str:
    """把代理传来的前缀规整成 "/site" 这样的安全形式，非法输入一律返回空串。

    拒绝：不以 / 开头、含 ".."、含 "//"、含引号/尖括号/反斜杠等可疑字符。
    """
    if not raw or not isinstance(raw, str):
        return ""
    candidate = raw.split(",")[0].strip()
    if not candidate.startswith("/"):
        return ""
    if ".." in candidate or "//" in candidate:
        return ""
    if any(ch in candidate for ch in '<>"\'`\\'):
        return ""
    candidate = candidate.rstrip("/")
    if not candidate:
        return ""
    if not SAFE_PREFIX_RE.match(candidate):
        return ""
    return candidate


def current_prefix() -> str:
    """优先信任可信代理注入的 X-Forwarded-Prefix，其次用 BASE_PATH 兜底直连场景。"""
    return normalize_prefix(request.headers.get(PREFIX_HEADER)) or normalize_prefix(
        os.environ.get("BASE_PATH")
    )


class PrefixStripMiddleware:
    """兼容两种代理行为：剥掉前缀（/site/api/profile）或保留前缀转发。

    只要请求路径以已知前缀开头，就先剥掉再进 Flask 路由，保证两种部署方式都能命中。
    """

    def __init__(self, wsgi_app):
        self.wsgi_app = wsgi_app

    def __call__(self, environ, start_response):
        prefix = normalize_prefix(environ.get("HTTP_X_FORWARDED_PREFIX")) or normalize_prefix(
            os.environ.get("BASE_PATH")
        )
        path = environ.get("PATH_INFO") or ""
        if prefix and (path == prefix or path.startswith(prefix + "/")):
            environ["PATH_INFO"] = path[len(prefix):] or "/"
            script_name = environ.get("SCRIPT_NAME") or ""
            environ["SCRIPT_NAME"] = script_name + prefix
        return self.wsgi_app(environ, start_response)


app.wsgi_app = PrefixStripMiddleware(app.wsgi_app)


# --------------------------------------------------------------------------
# 页面与静态资源
# --------------------------------------------------------------------------
def security_headers(response: Response) -> Response:
    # base-uri 'self'：允许 <base> 生效（'none' 会让 base 被忽略）；
    # frame-ancestors *：平台预览会用 iframe 嵌入，因此不限制祖先来源。
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; "
        "img-src 'self' data:; "
        "style-src 'self'; "
        "script-src 'self'; "
        "connect-src 'self'; "
        "base-uri 'self'; "
        "form-action 'self'; "
        "frame-ancestors *",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    return response


def content_error_response(error: ContentError, as_json: bool = False) -> Response:
    """内容不合法时显式报错：日志留痕 + 明确的 500 响应，不出半成品页面。"""
    app.logger.error("content.json 校验失败：%s", error)
    if as_json:
        response = jsonify({"error": "content_invalid", "detail": str(error)})
        response.status_code = 500
        return security_headers(response)
    response = Response(
        "500 内容配置错误\n\ncontent.json 校验失败：" + str(error) + "\n",
        status=500,
        mimetype="text/plain",
    )
    response.headers["Content-Type"] = "text/plain; charset=utf-8"
    return security_headers(response)


def render_index() -> Response:
    content = load_content()
    prefix = current_prefix()
    base_href = f"{prefix}/" if prefix else "./"
    html = render_template(
        "index.html",
        base_href=base_href,
        name=content["name"],
        role=content["role"],
        page_title=content["page_title"],
        initial=content["initial"],
        description=content["description"],
        updated=content["updated"],
        lede=content["lede"],
        contact=content["contact"],
        sections=content["sections"],
        year=datetime.now(timezone.utc).year,
    )

    response = Response(html, mimetype="text/html")
    response.headers["Content-Type"] = "text/html; charset=utf-8"
    response.headers["Cache-Control"] = "no-store"
    return security_headers(response)


@app.get("/")
@app.get("/index.html")
def index() -> Response:
    try:
        return render_index()
    except ContentError as error:
        return content_error_response(error)


@app.get("/assets/<path:filename>")
def assets(filename: str) -> Response:
    response = send_from_directory(ASSETS_DIR, filename, max_age=3600)
    response.headers["Cache-Control"] = "public, max-age=3600"
    return security_headers(response)


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status=204)


# --------------------------------------------------------------------------
# 接口
# --------------------------------------------------------------------------
@app.get("/api/profile")
def api_profile():
    try:
        content = load_content()
    except ContentError as error:
        return content_error_response(error, as_json=True)

    prefix = current_prefix()
    endpoint = f"{prefix}/api/profile" if prefix else "/api/profile"
    payload = {
        "name": content["name"],
        "role": content["role"],
        "pageTitle": content["page_title"],
        "lede": content["lede"],
        "updated": content["updated"],
        "endpoint": endpoint,
        "sectionCount": len(content["sections"]),
        "sections": [
            {
                "key": section["key"],
                "no": section["no"],
                "title": section["title"],
                "text": section["text"],
                "length": section["length"],
            }
            for section in content["sections"]
        ],
    }
    response = jsonify(payload)
    response.headers["Cache-Control"] = "no-store"
    return security_headers(response)


@app.get("/healthz")
def healthz():
    """健康检查同时校验内容源：content.json 坏了就是 503，不假装健康。"""
    try:
        content = load_content()
    except ContentError as error:
        app.logger.error("healthz 失败：%s", error)
        response = jsonify({"status": "error", "detail": str(error)})
        response.status_code = 503
        return security_headers(response)

    return jsonify(
        {
            "status": "ok",
            "sections": len(content["sections"]),
            "pid": os.getpid(),
            "startedAt": STARTED_AT,
        }
    )


@app.errorhandler(500)
def internal_error(error):
    """兜底 500：不留裸 Werkzeug 页面，直接说明是服务内部错误并给出排查线索。

    常见成因：改了 app.py 但进程没重启（旧代码 + 新模板 → Jinja UndefinedError）。
    这里不吞异常——原异常已被 Flask 记录到日志，响应里也给出来源，便于对照。
    """
    original = getattr(error, "original_exception", None) or error
    app.logger.exception("未捕获异常：%r", original)
    message = (
        "500 服务内部错误\n\n"
        f"原因：{original.__class__.__name__}: {original}\n"
        f"进程：pid={os.getpid()} 启动于 {STARTED_AT}\n"
        "排查顺序：1) 看服务日志里的 traceback；2) 改了 app.py 需重启进程"
        "（只改 content.json / index.html / styles.css 不用重启）；"
        "3) /healthz 可查看内容源是否合规。\n"
    )
    response = Response(message, status=500, mimetype="text/plain")
    response.headers["Content-Type"] = "text/plain; charset=utf-8"
    return security_headers(response)


@app.errorhandler(404)
def not_found(_error):
    if request.path.startswith("/api/"):
        response = jsonify({"error": "not_found", "path": request.path})
        response.status_code = 404
        return security_headers(response)
    response = Response("404 Not Found", status=404, mimetype="text/plain")
    response.headers["Content-Type"] = "text/plain; charset=utf-8"
    return security_headers(response)


if __name__ == "__main__":
    # 启动横幅：pid + 启动时间 + 内容源路径，便于确认「跑的是不是新代码」
    print(
        f"[start] pid={os.getpid()} startedAt={STARTED_AT} port={PORT} content={CONTENT_FILE}",
        flush=True,
    )
    app.run(host="0.0.0.0", port=PORT, threaded=True)
