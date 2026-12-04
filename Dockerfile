# ---- Stage 1: Build frontend ----
FROM node:24-alpine AS frontend-builder

WORKDIR /app/frontend
ENV CI=true
ENV DISABLE_TELEMETRY=1
RUN npm install --global pnpm@10.33.4
COPY frontend-vben/ ./
RUN pnpm install --frozen-lockfile
ARG VITE_BASE_PATH=/
ENV VITE_BASE=${VITE_BASE_PATH}
RUN pnpm -F @vben/web-antd run build

# ---- Stage 2: Python runtime ----
FROM python:3.13-slim

WORKDIR /app

RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g; s|security.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources

# Install system dependencies (including OpenCV / ONNX / CJK PDF font support)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libglib2.0-0 \
    libgomp1 \
    libgl1 \
    libxcb1 \
    fonts-noto-cjk \
    && rm -rf /var/lib/apt/lists/*

# Copy backend
COPY requirements.txt ./
RUN pip config set global.index-url https://mirrors.aliyun.com/pypi/simple/ \
    && pip config set global.trusted-host mirrors.aliyun.com
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/
COPY app/templates/ ./app/templates/

# Copy frontend build output
COPY --from=frontend-builder /app/frontend/apps/web-antd/dist /app/app/static

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/api/health', timeout=3)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
