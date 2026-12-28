#!/usr/bin/env bash
# MON-02: ghi trạng thái, healthcheck, số lần khởi động lại của từng container. Chạy mỗi phút bằng cron.
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
. scripts/lib-metrics.sh
project="${COMPOSE_PROJECT_NAME:-procurement-dev}"
ids="$(docker ps -aq --filter "label=com.docker.compose.project=$project")"
{
  echo "procurement_container_status_timestamp_seconds $(date +%s)"
  if [ -n "$ids" ]; then
    # shellcheck disable=SC2086
    docker inspect --format '{{index .Config.Labels "com.docker.compose.service"}} {{.State.Status}} {{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}} {{.RestartCount}}' $ids |
      while read -r service status health restarts; do
        [ "$service" = rustfs-init ] && continue   # chạy một lần rồi thoát là đúng
        running=0; [ "$status" = running ] && running=1
        unhealthy=0; [ "$health" = unhealthy ] && unhealthy=1
        echo "procurement_container_running{service=\"$service\"} $running"
        echo "procurement_container_unhealthy{service=\"$service\"} $unhealthy"
        echo "procurement_container_restarts{service=\"$service\"} $restarts"
      done
  fi
} | write_metrics containers
