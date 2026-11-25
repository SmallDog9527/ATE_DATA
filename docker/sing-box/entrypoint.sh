#!/bin/sh
set -eu

CONFIG_DIR="/etc/sing-box"
STATE_DIR="${CONFIG_DIR}/.state"
DATA_DIR="/var/lib/sing-box"
CONFIG_FILE="${CONFIG_DIR}/config.json"
BACKUP_FILE="${STATE_DIR}/last_valid.json"
RELOAD_FLAG="${STATE_DIR}/reload.flag"
STATUS_FILE="${STATE_DIR}/status.json"

mkdir -p "${CONFIG_DIR}" "${STATE_DIR}" "${DATA_DIR}"

if [ ! -f "${CONFIG_FILE}" ]; then
  cat <<'EOF' > "${CONFIG_FILE}"
{
  "log": { "level": "info", "timestamp": true },
  "dns": { "servers": [{ "type": "local", "tag": "local" }] },
  "experimental": {
    "clash_api": { "external_controller": "0.0.0.0:9090", "default_mode": "rule" }
  },
  "inbounds": [
    { "type": "mixed", "tag": "mixed-in", "listen": "0.0.0.0", "listen_port": 7890 }
  ],
  "outbounds": [
    { "type": "direct", "tag": "direct" }
  ],
  "route": { "default_domain_resolver": "local", "final": "direct" }
}
EOF
fi

SB_PID=""

write_status() {
  ok_val="$1"
  err_msg="$2"
  ts="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  escaped_err="$(printf '%s' "$err_msg" | tr '\n' ' ' | sed 's/"/\\"/g')"
  printf '{"ok":%s,"updated_at":"%s","error":"%s"}\n' "$ok_val" "$ts" "$escaped_err" > "${STATUS_FILE}.tmp"
  mv -f "${STATUS_FILE}.tmp" "${STATUS_FILE}"
}

start_singbox() {
  if sing-box check -D "${DATA_DIR}" -c "${CONFIG_FILE}" > /tmp/sb_check.out 2> /tmp/sb_check.err; then
    cp -f "${CONFIG_FILE}" "${BACKUP_FILE}"
    sing-box -D "${DATA_DIR}" -c "${CONFIG_FILE}" run &
    SB_PID=$!
    write_status "true" ""
    echo "[sing-box-supervisor] Started sing-box pid=${SB_PID}"
  else
    err_txt="$(cat /tmp/sb_check.err 2>/dev/null || echo 'config check failed')"
    echo "[sing-box-supervisor] Config validation failed: ${err_txt}" >&2
    write_status "false" "${err_txt}"
    if [ -f "${BACKUP_FILE}" ]; then
      cp -f "${BACKUP_FILE}" "${CONFIG_FILE}"
      sing-box -D "${DATA_DIR}" -c "${CONFIG_FILE}" run &
      SB_PID=$!
      echo "[sing-box-supervisor] Rolled back to last valid config pid=${SB_PID}"
    fi
  fi
}

stop_singbox() {
  if [ -n "${SB_PID}" ] && kill -0 "${SB_PID}" 2>/dev/null; then
    kill -TERM "${SB_PID}" 2>/dev/null || true
    wait "${SB_PID}" 2>/dev/null || true
  fi
  SB_PID=""
}

cleanup() {
  echo "[sing-box-supervisor] Shutting down..."
  stop_singbox
  exit 0
}

trap cleanup TERM INT

calc_hash() {
  sha256sum "${CONFIG_FILE}" 2>/dev/null | awk '{print $1}'
}

start_singbox
LAST_HASH="$(calc_hash)"

while true; do
  sleep 1
  if [ -n "${SB_PID}" ] && ! kill -0 "${SB_PID}" 2>/dev/null; then
    echo "[sing-box-supervisor] Process exited unexpectedly, restarting..." >&2
    SB_PID=""
    sleep 1
    start_singbox
    LAST_HASH="$(calc_hash)"
    continue
  fi

  CUR_HASH="$(calc_hash)"
  if [ "${CUR_HASH}" != "${LAST_HASH}" ] || [ -f "${RELOAD_FLAG}" ]; then
    rm -f "${RELOAD_FLAG}"
    echo "[sing-box-supervisor] Detected config update, validating..."
    if sing-box check -D "${DATA_DIR}" -c "${CONFIG_FILE}" > /tmp/sb_check.out 2> /tmp/sb_check.err; then
      stop_singbox
      start_singbox
      LAST_HASH="$(calc_hash)"
    else
      err_txt="$(cat /tmp/sb_check.err 2>/dev/null || echo 'config check failed')"
      echo "[sing-box-supervisor] Rejected invalid config, keeping current process: ${err_txt}" >&2
      write_status "false" "${err_txt}"
      LAST_HASH="${CUR_HASH}"
    fi
  fi
done
