FROM python:3.12-slim

WORKDIR /app

# Layer 1 — CPU-only PyTorch (largest dep, changes rarely)
# Installed before requirements.txt so it doesn't get re-downloaded when
# other deps change. The CPU wheel is ~350 MB vs ~2 GB for the CUDA build.
RUN pip install --no-cache-dir \
    torch \
    --index-url https://download.pytorch.org/whl/cpu

# Layer 2 — sentence-transformers + all other deps (changes rarely)
# Copying only requirements.txt means this layer is invalidated only when
# requirements.txt changes, not when application code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Layer 3 — pre-bake the embedding model (changes only if EMBED_MODEL changes)
# Cached at /root/.cache/huggingface inside the image, so containers start
# instantly without a runtime download.
RUN python -c "\
from sentence_transformers import SentenceTransformer; \
SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"

# Layer 4 — git + git-lfs for cloning manuscript data into the bind-mounted data/ directory.
# Placed after all pip layers so code changes (Layer 5) don't invalidate this.
RUN apt-get update && \
    apt-get install -y --no-install-recommends git git-lfs && \
    git lfs install && \
    rm -rf /var/lib/apt/lists/*

# Layer 5 — application code (changes frequently; kept last)
COPY . .

# Runtime defaults — overridden by compose.yaml
ENV DB_PATH=/app/db/exegete.db \
    TRANSLATE_API_BASE=http://ollama:11434/v1 \
    JUDGE_API_BASE=http://ollama:11434/v1
