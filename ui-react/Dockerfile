# syntax=docker/dockerfile:1.7
# ============================================================================
# Imagen de la UI React — servicio `ui-react` del monorepo ml_training.
# Contexto de build = carpeta ui-react/.
#   docker build -f ui-react/Dockerfile -t ml-training-ui-react ui-react
#
# Runtime: nginx sirve el bundle estatico y reenvia /api/* al FastAPI, de modo
# que el navegador nunca cruza de origen (sin cambios de CORS en la API).
# ============================================================================

# ---------------------------------------------------------------------------
# Stage 1 — builder
# ---------------------------------------------------------------------------
FROM node:22-alpine AS builder

ENV npm_config_audit=false \
    npm_config_fund=false

WORKDIR /build

COPY package.json package-lock.json* ./
# `npm ci` si hay lockfile committeado; si no, install (primer arranque).
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

# Prefijo publico donde se sirve la UI. '/' en local; '/app/' detras del ALB
# de produccion (mismo path que ocupaba Streamlit). Va horneado en el bundle.
ARG UI_BASE_PATH=/
ENV BASE_PATH=$UI_BASE_PATH

COPY . .
RUN npm run build

# ---------------------------------------------------------------------------
# Stage 2 — runtime
# ---------------------------------------------------------------------------
FROM nginx:1.27-alpine AS runtime

ARG GIT_SHA=unknown
ARG VERSION=dev
LABEL org.opencontainers.image.title="ml-training-ui-react" \
      org.opencontainers.image.description="Dashboard React de pronosticos (consume la API)" \
      org.opencontainers.image.source="https://github.com/abantodca/ml_training" \
      org.opencontainers.image.revision="${GIT_SHA}" \
      org.opencontainers.image.version="${VERSION}"

RUN apk add --no-cache curl gettext tini

# El bundle vive bajo el prefijo publico: con UI_BASE_PATH=/app/ los assets se
# generaron como /app/assets/... , asi que en disco tienen que estar en html/app.
ARG UI_BASE_PATH=/
ENV UI_BASE_PATH=$UI_BASE_PATH

COPY --from=builder /build/dist /tmp/dist
RUN target="/usr/share/nginx/html/${UI_BASE_PATH#/}" \
    && mkdir -p "$target" \
    && cp -a /tmp/dist/. "$target/" \
    && rm -rf /tmp/dist

COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.sh /docker-entrypoint-rnd.sh
RUN chmod +x /docker-entrypoint-rnd.sh

EXPOSE 80
STOPSIGNAL SIGQUIT

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost/healthz || exit 1

ENTRYPOINT ["/sbin/tini", "--", "/docker-entrypoint-rnd.sh"]
CMD ["nginx", "-g", "daemon off;"]
