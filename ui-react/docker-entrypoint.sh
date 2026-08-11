#!/bin/sh
# Entrypoint de la UI React: traduce el entorno en dos artefactos de runtime,
# default.conf (proxy a la API) y config.js (config del bundle), para que
# cambiar API_URL o los timeouts no exija reconstruir la imagen.
set -eu

API_URL="${API_URL:-http://api:8000}"
API_PROXY_READ_TIMEOUT="${API_PROXY_READ_TIMEOUT:-120s}"
MAX_UPLOAD_SIZE="${MAX_UPLOAD_SIZE:-32m}"

# Build-arg homonimo. Siempre con '/' final: el template lo concatena.
UI_BASE_PATH="${UI_BASE_PATH:-/}"
case "$UI_BASE_PATH" in */) ;; *) UI_BASE_PATH="$UI_BASE_PATH/" ;; esac

# nginx exige que proxy_pass no termine en '/' para conservar el prefijo /api.
API_URL="${API_URL%/}"

export API_URL API_PROXY_READ_TIMEOUT MAX_UPLOAD_SIZE UI_BASE_PATH

envsubst '${API_URL} ${API_PROXY_READ_TIMEOUT} ${MAX_UPLOAD_SIZE} ${UI_BASE_PATH}' \
  < /etc/nginx/templates/default.conf.template \
  > /etc/nginx/conf.d/default.conf

# config.js vive junto al index.html, es decir bajo el prefijo publico.
WEB_ROOT="/usr/share/nginx/html/${UI_BASE_PATH#/}"

cat > "${WEB_ROOT}config.js" <<EOF
window.__RND_CONFIG__ = {
  apiBasePath: "${API_BASE_PATH:-/api}",
  apiDisplayUrl: "${API_URL}",
  timeoutHealth: ${TIMEOUT_HEALTH:-5},
  timeoutRead: ${TIMEOUT_READ:-10},
  timeoutWrite: ${TIMEOUT_WRITE:-15},
  timeoutBatch: ${TIMEOUT_BATCH:-60},
  cacheTtlHealth: ${CACHE_TTL_HEALTH:-60},
  cacheTtlVarieties: ${CACHE_TTL_VARIETIES:-120},
  cacheTtlForecasts: ${CACHE_TTL_FORECASTS:-30}
};
EOF

echo "ui-react: sirviendo en ${UI_BASE_PATH} | proxy /api -> ${API_URL}"
exec "$@"
