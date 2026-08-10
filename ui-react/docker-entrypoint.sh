#!/bin/sh
# ============================================================================
# Entrypoint de la UI React.
#
# Traduce las variables de entorno del contenedor en dos artefactos de runtime:
#   1. /etc/nginx/conf.d/default.conf  — el proxy hacia la API,
#   2. /usr/share/nginx/html/config.js — la config que lee el bundle.
#
# Asi un cambio de API_URL o de timeouts NO requiere reconstruir la imagen,
# igual que el UI Streamlit leia API_URL del entorno.
# ============================================================================
set -eu

API_URL="${API_URL:-http://api:8000}"
API_PROXY_READ_TIMEOUT="${API_PROXY_READ_TIMEOUT:-120s}"
MAX_UPLOAD_SIZE="${MAX_UPLOAD_SIZE:-32m}"

# Horneado en la imagen por el build-arg homonimo. Siempre con '/' al final:
# el template lo concatena ("${UI_BASE_PATH}assets/").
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
