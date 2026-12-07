FROM node:22-bookworm-slim

WORKDIR /app

# Use Tsinghua Debian mirror with retries and install Python 3 + build tools
RUN if [ -f /etc/apt/sources.list.d/debian.sources ]; then \
      sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list.d/debian.sources; \
    elif [ -f /etc/apt/sources.list ]; then \
      sed -i 's/deb.debian.org/mirrors.tuna.tsinghua.edu.cn/g' /etc/apt/sources.list; \
    fi && \
    apt-get -o Acquire::Retries=3 update && \
    apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
      python3 \
      python3-pip \
      python3-venv \
      build-essential \
      git \
      curl \
      ca-certificates \
      libgl1 \
      libglib2.0-0 \
      libgomp1 && \
    rm -rf /var/lib/apt/lists/*

# Enable pnpm matching dsh/package.json
RUN corepack enable && corepack prepare pnpm@11.7.0 --activate

# Create Python virtual environment and install backend dependencies
RUN python3 -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt \
    -i https://pypi.tuna.tsinghua.edu.cn/simple && \
    /opt/venv/bin/python3 -c "from rapidocr_onnxruntime import RapidOCR; ocr = RapidOCR(); print('Preloaded RapidOCR models successfully')"

# Install DSH monorepo Node dependencies for Linux
COPY dsh /app/dsh
RUN cd /app/dsh && \
    pnpm config set registry https://registry.npmmirror.com && \
    pnpm install --no-frozen-lockfile

# Install web profile plugins/dependencies for Linux
COPY plugins /app/plugins
COPY seed/home/profiles/web/package.json seed/home/profiles/web/pnpm-lock.yaml seed/home/profiles/web/pnpm-workspace.yaml seed/home/profiles/web/.npmrc /app/home/profiles/web/
RUN cd /app/home/profiles/web && \
    pnpm config set registry https://registry.npmmirror.com && \
    pnpm install --no-frozen-lockfile

# Install Linux native system module and pre-download embedding model in cached layers
RUN apt-get -o Acquire::Retries=3 update && \
    apt-get -o Acquire::Retries=3 install -y --no-install-recommends musl-tools && \
    rm -rf /var/lib/apt/lists/* && \
    pnpm --dir /app/dsh/native/system run build:ts && \
    pnpm --dir /app/dsh/native/system run build:native

RUN mkdir -p /app/.seed/data/fastembed_cache && \
    for i in 1 2 3 4; do \
      HF_ENDPOINT=https://hf-mirror.com OMP_NUM_THREADS=1 FASTEMBED_THREADS=1 /opt/venv/bin/python3 -c \
      "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-zh-v1.5', cache_dir='/app/.seed/data/fastembed_cache', threads=1)" && break; \
      echo "Retry fastembed download attempt $i/4..."; \
      if [ "$i" = "4" ]; then exit 1; fi; \
      sleep 5; \
    done

# Pre-build shared knowledge index in a dedicated cached layer before full code copy
COPY seed/data/knowledge /app/data/knowledge
COPY backend/runtime_config.py /app/backend/runtime_config.py
COPY backend/services/agent/__init__.py backend/services/agent/knowledge.py backend/services/agent/db.py backend/services/agent/callbacks.py backend/services/agent/context.py /app/backend/services/agent/
RUN cp -a /app/.seed/data/fastembed_cache /app/data/fastembed_cache && \
    mkdir -p /app/.seed/data/knowledge && \
    PYTHONPATH=/app/backend OMP_NUM_THREADS=1 FASTEMBED_THREADS=1 /opt/venv/bin/python3 -c "\
from services.agent.knowledge import _get_embedder, build_global_index; \
emb = _get_embedder(); \
assert emb is not None, 'Failed to load fastembed model BAAI/bge-small-zh-v1.5'; \
total, errs = build_global_index(force=True, wipe=True); \
print('Pre-built KB chunks:', total, 'errors:', errs)" && \
    cp -a /app/data/knowledge/. /app/.seed/data/knowledge/ && \
    rm -rf /app/data/*

# Copy remaining application code and runtime seed template
COPY . /app
# Build DSH workspace host libraries (lib/ is gitignored) so external plugins can resolve @deepseek-ai/* exports
RUN cd /app/dsh && \
    node -e "const fs=require('fs'); const raw=fs.readFileSync('tsconfig.host.json','utf8').replace(/^\s*\/\/.*$/gm,''); const cfg=JSON.parse(raw); fs.writeFileSync('tsconfig.host.refs.json', JSON.stringify({files:[], references: cfg.references}, null, 2));" && \
    node --max-old-space-size=4096 ./node_modules/typescript/bin/tsc -b tsconfig.host.refs.json && \
    rm -f tsconfig.host.refs.json && \
    pnpm exec tsdown --env.DSH_BUILD_FACE host
# Build DSH client bundles and web frontend (lib/ and dist/ are gitignored)
RUN cd /app/dsh && \
    if [ -d node_modules/.pnpm/micromark-util-types@2.0.2 ] && [ -d node_modules/.pnpm/micromark-util-types@2.0.3 ]; then rm -rf node_modules/.pnpm/micromark-util-types@2.0.2 && ln -s micromark-util-types@2.0.3 node_modules/.pnpm/micromark-util-types@2.0.2; fi && \
    node -e "const fs=require('fs'); const raw=fs.readFileSync('tsconfig.client.json','utf8').replace(/^\s*\/\/.*$/gm,''); const cfg=JSON.parse(raw); fs.writeFileSync('tsconfig.client.refs.json', JSON.stringify({files:[], references: cfg.references}, null, 2));" && \
    node --max-old-space-size=4096 ./node_modules/typescript/bin/tsc -b tsconfig.client.refs.json && \
    rm -f tsconfig.client.refs.json && \
    pnpm exec tsdown --env.DSH_BUILD_FACE client && \
    pnpm run build:web
RUN mkdir -p /app/.seed/data /app/data/logs /app/home/skills /app/sessions /app/workspace && \
    cp -rn /app/seed/. /app/.seed/ && \
    rm -rf /app/seed && \
    sed -i 's/\r$//' /app/docker-entrypoint.sh && \
    chmod +x /app/docker-entrypoint.sh

ENV CHIP_NODE=node \
    CHIP_PYTHON=/opt/venv/bin/python3 \
    PORT=1234 \
    CHIP_DSH_PORT=5175

EXPOSE 1234

ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["node", "server_daemon.mjs"]
