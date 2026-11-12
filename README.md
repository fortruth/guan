# Sandy 的个人主页（四段纯排版单页）

面向普通大众的个人专业主页：**我是谁 / 专业方向 / 代表成果 / 联系我** 四段，
首屏两行「资深投资人 · 连续创业者 / Sandy 的个人履历」；
无配图、无外部字体，只用系统默认无衬线字体做纯排版；窄屏（≤720px / ≤360px）自动收成单列。

## 文件

| 路径 | 作用 |
| --- | --- |
| `content.json` | **唯一内容源**：姓名/角色/首屏两行（`lede`）/联系方式/四段文案；改文案只改这一个文件，刷新即生效 |
| `index.html` | Jinja 模板：单页结构（首屏 + 四段），文案全部由 `content.json` 渲染（输出仍是纯静态 HTML） |
| `assets/styles.css` | 纯排版规范：流式字号、62ch 行宽、单列断点、深浅色 |
| `assets/main.js` | 渐进增强：页脚时间戳、复制邮箱；失败不影响阅读 |
| `app.py` | Flask：直出页面并注入 `<base>`、托管静态资源、`/api/profile`、`/healthz` |
| `docs/page-spec.md` | 页面骨架 + 四段文案写作口径 + 可直接转 CSS 的排版规范 |
| `Dockerfile` | 单容器镜像，进程监听 8080，静态页与接口同源同端口 |
| `scripts/check_paths.py` | 子路径红线：禁止 `src="/`、`href="/`、`fetch("/`、`url(/` |
| `scripts/check_copy.py` | 文案闸门：四段 60~100 字 + 首屏两行齐全 + 履历事实核对 + **年份白名单** + 旧内容零残留 + `docs/page-spec.md` 引文一致 |
| `scripts/smoke.sh` | 直连 + `/site` 子路径的契约冒烟测试 |
| `exoself.publication.json` | 发布清单：UI 入口、API 清单、需要的配置（`BASE_PATH`） |

## 本地运行

```bash
cd webapp
python3 -m venv .venv && .venv/bin/pip install -i https://mirrors.aliyun.com/pypi/simple -r requirements.txt
.venv/bin/python app.py        # 打开 http://127.0.0.1:8080
```

启动横幅会打印 `pid / startedAt / content 路径`，`/healthz` 也返回同样的 `pid / startedAt`。

**改了什么要重启？**

| 改动 | 是否需要重启 |
| --- | --- |
| `content.json`（文案/邮箱/首屏） | 不需要（按 mtime 缓存，刷新即生效） |
| `index.html`（模板） | 不需要（`TEMPLATES_AUTO_RELOAD = True`） |
| `assets/*`（样式、脚本） | 不需要 |
| `app.py`（后端/校验/注入逻辑） | **必须重启**——旧进程不会加载新代码，症状通常是页面 500 且日志报 Jinja `UndefinedError` |

Docker：

```bash
docker build -t sandy-profile webapp
docker run --rm -p 8080:8080 sandy-profile
```

## 自检（提交前跑这三条）

```bash
python3 scripts/check_copy.py     # 字数 + 首屏两行 + 履历事实 + 旧内容残留 + 文档引文一致
python3 scripts/check_paths.py    # 子路径红线
BASE_URL=http://127.0.0.1:8080 bash scripts/smoke.sh
```

`smoke.sh` 覆盖：根路径 `/`、子路径 `/site/`（`X-Forwarded-Prefix`）、静态资源、`/api/profile`、`/healthz`、
非法前缀回退 `<base href="./">`、页面四段与接口逐段同源、首屏两行、履历事实（43 项机构名/年份/金额/职级）、旧内容零残留。

履历口径：四段摘要（每段 60~100 字），完整履历里未进摘要的条目（细分年份、投行/投资期项目明细、荣誉榜单等）
在 `docs/page-spec.md` 的「未进四段摘要的内容」表中逐项列明，扩详情页时照表补。

**时间口径**：素材 3 记录的 2026 年事实是 **创办 Tmax 智能体城邦**（已写进 `work` 段）；除该事件外，
素材没有其他 2026 年的任职、项目、荣誉或经营数据，`2026-11-11` 同时是内容更新时间戳。
四段只允许出现素材记录过的年份
（2004/2008/2010/2012/2015/2018/2021/2022/2023/2024/2025/2026），
`check_copy.py` 的 `DOCUMENTED_YEARS` 会拦下任何素材外年份（例如被顺手写进去的「2026 年再获某奖」）。

## 子路径部署

反向代理注入 `X-Forwarded-Prefix: /site` 时，页面自动注入 `<base href="/site/">`，
资源与 `api/profile` 均按相对路径解析；直连场景可用 `BASE_PATH=/site` 兜底。
CSP 已包含 `base-uri 'self'`，并放开 `frame-ancestors` 以便 iframe 预览。

## 部署上线

尚未执行：当前只有本机 `0.0.0.0:8080` 预览，没有公网地址。
上公网时把 `X-Forwarded-Prefix` 或 `BASE_PATH` 配好即可，无需改代码。
