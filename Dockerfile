FROM node:22-alpine AS dashboard
WORKDIR /d
COPY dashboard/package.json dashboard/package-lock.json ./
RUN npm ci
COPY dashboard/ ./
RUN npm run build

FROM python:3.12-slim
# EXTRAS=voice,embeddings gives the full image; EXTRAS= gives a small one without calls and video clips.
ARG EXTRAS=voice
RUN apt-get update \
 && apt-get install -y --no-install-recommends fonts-dejavu-core ${EXTRAS:+ffmpeg} \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY pyproject.toml README.md LICENSE LICENSE-CONTENT.md ./
COPY src ./src
COPY personas ./personas
COPY taxonomy ./taxonomy
# Slow or unstable connections: keep finished downloads between attempts, and try a few times.
RUN --mount=type=cache,target=/root/.cache/pip \
  for attempt in 1 2 3 4 5; do \
    pip install --retries 10 --timeout 60 ".${EXTRAS:+[${EXTRAS}]}" && exit 0; \
    echo "Attempt $attempt failed, trying again"; sleep 5; \
  done; exit 1
COPY --from=dashboard /d/dist ./dashboard
RUN useradd --create-home baitline && mkdir -p /app/data && chown -R baitline /app/data /app/personas
USER baitline
ENV BAITLINE_DATA_DIR=/app/data BAITLINE_PERSONAS_DIR=/app/personas
VOLUME /app/data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"
CMD ["baitline", "serve", "--host", "0.0.0.0"]
