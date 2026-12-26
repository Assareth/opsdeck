# Stage 1: Build React + Vite + Tailwind frontend (Bookworm glibc matches Stage 3)
FROM node:22-bookworm-slim@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Alpine Node runtime binary (matches the Alpine Python runtime; avoids glibc/musl mismatch)
FROM node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400 AS node-runtime

# Stage 3: Lightweight Docker CLI and Compose v2 binaries
FROM docker:29-cli@sha256:cc8dfc3346c62e18fef4a763004e6a4a09edbe23c2796b5a531bc416fea27439 AS docker-cli

# Stage 4: Rebuild Compose v5.8.1 with Go 1.27.5 and patched Go modules.
# Upstream v5.8.1 (latest at build time) links Go 1.27.4 standard library, x/net 0.60.0
# and OpenTelemetry 1.46.0, which trigger OSV advisories. The resulting binary is
# only shipped inside the deployer image layer; upstream source is not vendored.
FROM golang:1.27.5-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS compose-builder
RUN apk add --no-cache wget tar \
    && wget -qO /tmp/compose.tgz https://github.com/docker/compose/archive/refs/tags/v5.8.1.tar.gz \
    && mkdir -p /src \
    && tar -xzf /tmp/compose.tgz -C /src --strip-components=1
WORKDIR /src
RUN go get \
        go.opentelemetry.io/otel@v1.47.0 \
        go.opentelemetry.io/otel/sdk@v1.47.0 \
        go.opentelemetry.io/otel/trace@v1.47.0 \
        go.opentelemetry.io/otel/metric@v1.47.0 \
        go.opentelemetry.io/otel/exporters/otlp/otlptrace@v1.47.0 \
        go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracegrpc@v1.47.0 \
        go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp@v1.47.0 \
        go.opentelemetry.io/otel/exporters/otlp/otlpmetric/otlpmetricgrpc@v1.47.0 \
        go.opentelemetry.io/otel/exporters/otlp/otlpmetric/otlpmetrichttp@v1.47.0 \
        go.opentelemetry.io/otel/sdk/metric@v1.47.0 \
        go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp@v0.72.0 \
        go.opentelemetry.io/contrib/instrumentation/net/http/httptrace/otelhttptrace@v0.72.0 \
        golang.org/x/net@v0.64.0 \
        golang.org/x/crypto@v0.60.0 \
    && go build -trimpath \
        -ldflags "-s -w -X github.com/docker/compose/v5/internal.Version=v5.8.1" \
        -o /out/docker-compose ./cmd

# Stage 5: Python FastAPI production image (Alpine: minimal attack surface)
FROM python:3.12-alpine@sha256:3ed2b2d6f92e4b4fce1ae0ea0e6759f05799626387ec288962e947565ab7d3dc
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static \
    DATA_DIR=/app/data

ARG OPSDECK_UID=1000
ARG OPSDECK_GID=1000
RUN apk upgrade --no-cache \
    && apk add --no-cache libstdc++ \
    && addgroup -g "${OPSDECK_GID}" opsdeck \
    && adduser -D -H -u "${OPSDECK_UID}" -G opsdeck -h /tmp -s /sbin/nologin opsdeck

COPY --from=docker-cli /usr/local/bin/docker /usr/local/bin/docker
COPY --from=compose-builder /out/docker-compose /usr/local/lib/docker/cli-plugins/docker-compose
COPY --from=node-runtime /usr/local/bin/node /usr/local/bin/node
COPY --from=node-runtime /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -sf ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && ln -sf ../lib/node_modules/npm/bin/npx-cli.js /usr/local/bin/npx \
    && node -v && npm -v

COPY backend/requirements.txt backend/requirements.lock ./
RUN python3 -m pip install --no-cache-dir --upgrade "pip==26.3.1" \
    && rm -rf /usr/local/lib/python3.12/ensurepip/_bundled/* \
    && python3 -m pip install --no-cache-dir --require-hashes -r requirements.lock

COPY backend/app ./app
COPY --from=frontend-builder /frontend/dist ./static

RUN mkdir -p /app/data /app/data/runner-logs /app/ssh /srv/projects

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--limit-concurrency", "64", "--timeout-keep-alive", "30"]
