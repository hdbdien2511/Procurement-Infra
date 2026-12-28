#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
set -a; . ./.env; set +a
. scripts/lib-metrics.sh
mkdir -p backups
out="backups/${POSTGRES_DB}-$(date +%Y%m%d-%H%M%S).sql.gz"
done_ok=0
trap 'if [ "$done_ok" != 1 ]; then rm -f "$out"; backup_metrics db 0; fi' EXIT
docker compose exec -T postgres pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB" | gzip > "$out"
chmod 600 "$out"
done_ok=1
backup_metrics db 1
echo "Backup: $out"
