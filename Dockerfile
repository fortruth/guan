# 个人专业展示页 · 单容器镜像
# 说明：Flask 进程同时托管静态页面与 /api 接口，对外只监听 8080 一个端口。
#
# 构建环境约束（本机实测）：
#   · Debian 软件源不可用 → 本 Dockerfile 不做任何系统级软件安装，
#     直接使用自带 Python 3.13 + Node 24 的基础镜像；
#   · 唯一的外部依赖 Flask 是纯 Python 轻量包，安装时强制走阿里云镜像源；
#   · 构建期不下载模型/数据集，不使用需要本机编译的包。

FROM nikolaik/python-nodejs:python3.13-nodejs24

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    BASE_PATH="" \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖，利用镜像层缓存；-i 指向国内镜像源，避免官方源超时
COPY requirements.txt ./
RUN pip install -i https://mirrors.aliyun.com/pypi/simple -r requirements.txt

# 应用代码：后端、页面、静态资源
COPY app.py index.html content.json ./
COPY assets ./assets

# 以非 root 用户运行
RUN useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser

# 平台探针走 /（首页返回 200），容器内健康检查复用同一个进程的 /healthz
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
  CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).status == 200 else 1)"

CMD ["python", "app.py"]
