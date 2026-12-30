#!/usr/bin/env bash
# Bật bộ giám sát trên VM Dev (README mục 14). Chạy lại nhiều lần được.
#   bash scripts/enable-monitoring.sh
# Prod không dùng script này.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] || { echo "Thiếu file .env" >&2; exit 1; }

# Không source .env: MIGRATE_CMD có dấu cách.
get() { sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r'; }
put() {
  if grep -q "^$1=" .env; then sed -i "s|^$1=.*|$1=$2|" .env; else printf '\n%s=%s\n' "$1" "$2" >>.env; fi
}

user=$(get PG_MONITOR_USER)
[ -n "$user" ] || { user=monitor; put PG_MONITOR_USER "$user"; }
pass=$(get PG_MONITOR_PASSWORD)
if [ -z "$pass" ] || [ "$pass" = CHANGE_ME ]; then
  pass=$(openssl rand -hex 24)
  put PG_MONITOR_PASSWORD "$pass"
fi

bridge=$(ip -4 -o addr show docker0 | awk '{split($4, a, "/"); print a[1]}')
[ -n "$bridge" ] || { echo "Không tìm thấy card docker0" >&2; exit 1; }
put NODE_EXPORTER_LISTEN "$bridge:9100"
# Để mọi lệnh "docker compose" và trình deploy sau này vẫn nạp bộ giám sát.
put COMPOSE_FILE docker-compose.yml:docker-compose.monitoring.yml

# Tài khoản DB chỉ đọc số liệu
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 -v u="$user" -v p="$pass" \
  -U "$(get POSTGRES_USER)" -d "$(get POSTGRES_DB)" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN', :'u') WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'u') \gexec
ALTER ROLE :"u" PASSWORD :'p';
GRANT pg_monitor TO :"u";
ALTER SYSTEM SET log_min_duration_statement = 1000;
SELECT pg_reload_conf();
SQL

compose=(docker compose -f docker-compose.yml -f docker-compose.monitoring.yml)
"${compose[@]}" up -d --no-deps prometheus alertmanager node-exporter cadvisor blackbox \
  postgres-exporter redis-exporter loki alloy api

for _ in $(seq 30); do
  if "${compose[@]}" exec -T api wget -qO- http://prometheus:9090/-/ready >/dev/null 2>&1; then
    "${compose[@]}" ps
    echo "Xong. Tải lại trang Giám sát hạ tầng sau khoảng 1 phút."
    echo "Trạng thái container và sao lưu cần thêm cron: xem monitoring/cron.example."
    exit 0
  fi
  sleep 2
done
echo "api chưa gọi được Prometheus. Xem: ${compose[*]} logs prometheus" >&2
exit 1
